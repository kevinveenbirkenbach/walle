import secrets
import sys
import termios
import uuid

from . import attached, home
from .choose import choose
from .host import RefusedError, human, printable, run, undisturbed

LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"
LABEL = "homedisk"
LOCKED_LABEL = "homedisk-locked"
SECOND_SCREEN = "\x1b[?1049h\x1b[H"
FIRST_SCREEN = "\x1b[?1049l"


def show_loss(disk):
    size = human(int(disk["size"]))
    print(f"{disk['path']}, {size}, {attached.model_of(disk)}")
    print("Everything on it will be lost:")
    for volume in attached.volumes(disk):
        kind = volume["fstype"] or "nothing recognisable"
        label = printable(volume["label"] or "no label")
        print(f"  {volume['path']}: {human(int(volume['size']))}, {kind}, {label}")
    print("Old files that were never encrypted can still be found with special tools,")
    print("until new ones cover them.")


def ask(prompt):
    """
    Args:
        prompt: what the owner is asked.

    Returns:
        What is typed from now on; keys pressed before do not count.
    """
    termios.tcflush(sys.stdin, termios.TCIFLUSH)
    return input(prompt)


def confirmed(serial, disk):
    """
    Args:
        serial: serial of the disk.
        disk: the disk the owner was shown.

    Returns:
        The same disk, checked again after the owner typed its serial.

    Raises:
        RefusedError: the typed serial differs or the disk changed meanwhile.
    """
    if ask("Type the serial of this disk to erase it: ").strip() != serial:
        raise RefusedError("the typed serial differs; nothing was changed")
    again = choose(serial)
    if (again["path"], again["size"]) != (disk["path"], disk["size"]):
        raise RefusedError("the disk was plugged in anew; nothing was changed")
    return again


def show_once(passphrase):
    """
    Args:
        passphrase: shown on a second screen, which leaves no trace in the
            terminal's history.
    """
    print(SECOND_SCREEN + "Second passphrase for your safe.")
    print("It is shown once and stored nowhere:")
    print(f"\n    {passphrase}\n")
    try:
        ask("Write it down, then press Enter. ")
    finally:
        print(FIRST_SCREEN, end="", flush=True)


def new_passphrase():
    groups = ["".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(6)]
    return "-".join(groups)


def erase(disk):
    """
    Args:
        disk: the confirmed disk.
    """
    for volume in attached.volumes(disk):
        run(["wipefs", "--all", volume["path"]])
    run(["wipefs", "--all", disk["path"]])
    run(["udevadm", "settle"])
    run(["blockdev", "--rereadpt", disk["path"]])
    run(["udevadm", "settle"])


def encrypt(path, passphrase):
    """
    Args:
        path: the erased disk.
        passphrase: second way in, for the owner's safe.

    Returns:
        UUID of the encrypted disk.
    """
    identity = str(uuid.uuid4())
    key = str(home.write_key(identity))
    naming = ["--uuid", identity, "--label", LOCKED_LABEL, "--key-file", key]
    command = ["cryptsetup", "luksFormat", "--batch-mode", "--type", "luks2"]
    run([*command, *naming, *home.KEY_COST, path])
    adding = ["cryptsetup", "luksAddKey", "--batch-mode", "--key-file", key, path, "-"]
    run(adding, passphrase.encode())
    opening = ["cryptsetup", "open", "--type", "luks", "--key-file", key, path]
    try:
        with undisturbed():
            run([*opening, home.MAPPER.name])
        run(["mkfs.ext4", "-q", "-L", LABEL, "-m", "0", str(home.MAPPER)])
    finally:
        with undisturbed():
            run(["udevadm", "settle"])
            if home.MAPPER.exists():
                run(["cryptsetup", "close", home.MAPPER.name])
    return identity


def prepare(serial, owner, admin):
    """
    Args:
        serial: what the owner typed after SERIAL=.
        owner: user id of the box's root on this computer.
        admin: login that copies media to the disk.
    """
    disk = choose(serial)
    show_loss(disk)
    disk = confirmed(serial, disk)
    passphrase = new_passphrase()
    print("Encrypting and formatting.", flush=True)
    erase(disk)
    identity = encrypt(disk["path"], passphrase)
    show_once(passphrase)
    home.finish(identity, "ext4", owner, admin)
