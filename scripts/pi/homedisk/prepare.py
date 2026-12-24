import secrets
import sys
import termios
import uuid

from . import attached, hardware, home
from .choose import chosen
from .contents import refuse_open
from .host import RefusedError, human, run, told, undisturbed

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
        kind = told(volume["fstype"], "nothing recognisable")
        label = told(volume["label"], "no label")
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


def confirm(serial):
    """
    Args:
        serial: serial of the disk the owner was shown.

    Raises:
        RefusedError: the typed serial differs.
    """
    if ask("Type the serial of this disk to erase it: ").strip() != serial:
        raise RefusedError("the typed serial differs; nothing was changed")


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
    fresh = home.new_key(identity)
    naming = ["--uuid", identity, "--label", LOCKED_LABEL, "--key-file", str(fresh)]
    command = ["cryptsetup", "luksFormat", "--batch-mode", "--type", "luks2"]
    run([*command, *naming, *home.KEY_COST, path])
    key = str(home.keep_key(fresh))
    adding = ["cryptsetup", "luksAddKey", "--batch-mode", "--key-file", key, path, "-"]
    run(adding, passphrase.encode())
    return identity


def make_file_system(path, key):
    """
    Args:
        path: the encrypted disk.
        key: file of the key that opens it.
    """
    opening = ["cryptsetup", "open", "--type", "luks", "--key-file", str(key), path]
    refuse_open(home.MAPPER)
    try:
        with undisturbed():
            run([*opening, home.MAPPER.name])
        run(["mkfs.ext4", "-q", "-L", LABEL, "-m", "0", str(home.MAPPER)])
    finally:
        with undisturbed():
            run(["udevadm", "settle"])
            if home.MAPPER.exists():
                run(["cryptsetup", "close", home.MAPPER.name])


def prepare(serial, finish):
    """
    Args:
        serial: the disk that loses its content once the owner typed this again.
        finish: function for the empty, encrypted disk; it gets the UUID and ext4.
    """
    with chosen(serial) as (disk, refuse_taken):
        show_loss(disk)
        for line in hardware.cases_of(attached.disks()):
            print(line)
        confirm(serial)
        refuse_taken()
        print("Encrypting.", flush=True)
        erase(disk)
        passphrase = new_passphrase()
        identity = encrypt(disk["path"], passphrase)
        show_once(passphrase)
        print("Formatting.", flush=True)
        make_file_system(disk["path"], home.key_of(identity))
    finish(identity, "ext4")
