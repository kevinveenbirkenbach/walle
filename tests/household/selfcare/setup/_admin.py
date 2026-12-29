#!/usr/bin/env -S python3 -S -E -B
import os
import signal
import sys

import _rights as rights

STAND = os.environ["STAND"]
ONE_RUN = ("walle-watch.service", "walle-sign.service", "walle-judge.service")


def rows(name):
    """Args:
        name: passwd or group.

    Returns:
        Its lines, split into fields.
    """
    return [line.split(":") for line in rights.lines(f"{STAND}/accounts/{name}")]


def real(words):
    """Args:
        words: command and arguments; what it starts is real too.

    Returns:
        Its exit status.
    """
    path = os.environ["PATH"].split(f"{STAND}/bin:")[-1]
    return os.spawnvpe(os.P_WAIT, words[0], words, os.environ | {"PATH": path})


def refuse(text):
    """Args:
        text: why the command does not work.

    Returns:
        The exit status of a failure.
    """
    print(text, file=sys.stderr)
    return 1


def identify(words):
    """Args:
        words: -u alone, or -u, -g or -Gn and a name.

    Returns:
        Exit status.
    """
    if words == ["-u"]:
        print(0)
        return 0
    want, name = words
    (user,) = [row for row in rows("passwd") if row[0] == name]
    groups = [g[0] for g in rows("group") if g[2] == user[3] or name in g[3].split(",")]
    print({"-u": user[2], "-g": user[3], "-Gn": " ".join(groups)}[want])
    return 0


def getent(words):
    """Args:
        words: passwd, group or ahostsv4, and maybe a name.

    Returns:
        Exit status.
    """
    if words[0] == "ahostsv4":
        print(f"192.0.2.9 STREAM {words[1]}")
        return 0
    found = [row for row in rows(words[0]) if words[1:] in ([], row[:1])]
    print("\n".join(":".join(row) for row in found))
    return 0 if found else 2


def useradd(words):
    """Args:
        words: options and the name.

    Returns:
        Exit status.
    """
    name, number = words[-1], 900 + len(rows("passwd"))
    for file, line in (
        ("passwd", f"{name}:x:{number}:{number}::/nowhere:/bin/false\n"),
        ("group", f"{name}:x:{number}:\n"),
    ):
        with open(f"{STAND}/accounts/{file}", "a", encoding="utf-8") as accounts:
            accounts.write(line)
    return 0


def install(words):
    """Args:
        words: as for install; the folders of -d come after -m and its mode.

    Returns:
        Exit status.
    """
    who, plain, words = {"-o": "root", "-g": "root"}, ["install"], list(words)
    while words:
        word = words.pop(0)
        if word in who:
            who[word] = words.pop(0)
        else:
            plain.append(word)
    status = real(plain)
    made = plain[4:] if plain[1] == "-d" else plain[-1:]
    new = {path: (who["-o"], who["-g"]) for path in made}
    rights.keep(STAND, rights.owners(STAND) | new)
    return status


def move(words):
    """Args:
        words: maybe an option, the old and the new place.

    Returns:
        Exit status.
    """
    status, (old, new) = real(["mv", *words]), words[-2:]
    if status:
        return status
    table = rights.owners(STAND)
    moved = {path for path in table if f"{path}/".startswith(f"{old}/")}
    gone = {path for path in table if f"{path}/".startswith(f"{new}/")}
    stay = {path: table[path] for path in table.keys() - moved - gone}
    came = {f"{new}{path.removeprefix(old)}": table[path] for path in moved}
    rights.keep(STAND, stay | came)
    return status


def runuser(words):
    """Args:
        words: -u, the account, --, and the program with its settings behind --etc.

    Returns:
        Exit status; the account must be allowed to read the program and the settings.
    """
    account, command = words[1], words[3:]
    for place in (os.getcwd(), command[command.index("--etc") + 1]):
        for folder, folders, files in os.walk(place):
            for name in (".", *folders, *files):
                path = os.path.normpath(f"{folder}/{name}")
                if not rights.may(STAND, account, path, 4):
                    return refuse(f"{path}: Permission denied")
    return os.spawnvp(os.P_WAIT, command[0], command)


def mark(units, folder, there):
    """Args:
        units: names of units.
        folder: active or enabled.
        there: True to set it, False to take it away.

    Returns:
        Exit status; a unit without a file fails.
    """
    for unit in units:
        if not os.path.exists(f"{STAND}/etc/systemd/system/{unit}"):
            return refuse(f"Unit {unit} not found.")
        file = f"{STAND}/{folder}/{unit}"
        if there:
            os.close(os.open(file, os.O_CREAT))
        elif os.path.exists(file):
            os.remove(file)
    return 0


def switch(verb, units, now):
    """Args:
        verb: enable, disable, start, stop or another one that changes no state.
        units: names of units.
        now: True when enable and disable also start and stop.

    Returns:
        Exit status.
    """
    status = 0
    if verb in ("enable", "disable"):
        status = mark(units, "enabled", verb == "enable")
    if verb in ("start", "stop") or now:
        stay = [unit for unit in units if unit not in ONE_RUN]
        status = status or mark(stay, "active", verb in ("start", "enable"))
    return status


def systemctl(words):
    """Args:
        words: verb, options and units; only the units of walle keep a state.

    Returns:
        Exit status.
    """
    verb = words[0]
    units = [word for word in words[1:] if word.startswith("walle-")]
    if verb in ("list-units", "list-jobs", "--version"):
        return real([f"{STAND}/bin/systemctl", *words])
    if verb in ("is-active", "is-enabled"):
        known = f"{STAND}/{verb.removeprefix('is-')}/{units[0]}"
        return 0 if os.path.exists(known) else 3
    return switch(verb, units, "--now" in words)


def make_key(words):
    """Args:
        words: options, -f and the path of the new key.

    Returns:
        Exit status.
    """
    for path in (words[-1], f"{words[-1]}.pub"):
        with open(path, "w", encoding="utf-8") as key:
            key.write("ssh-ed25519 made-up\n")
    return 0


def build(_):
    """Returns:
        Exit status. The file build says how the start images become: good, poor when a
        file is missing in them, or broken when the disk is full in the middle of the first.
    """
    (how,) = rights.lines(f"{STAND}/build")
    parts = [] if how == "poor" else ["bin/cryptroot-unlock"]
    if os.path.exists(f"{STAND}/etc/initramfs-tools/hooks/walle-locked"):
        parts += ["bin/dbclient", "etc/walle-locked/key"]
        parts += ["scripts/init-premount/walle-locked"]
    for folder, _folders, files in os.walk(f"{STAND}/boot"):
        for name in files:
            with open(f"{folder}/{name}", "w", encoding="utf-8") as image:
                image.write("half" if how == "broken" else "\n".join(parts))
            if how == "broken":
                return refuse("No space left on device")
    return 0


COMMANDS = {
    "cp": lambda words: real(["cp", *words]),
    "dbclient": lambda _: 0,
    "getent": getent,
    "id": identify,
    "install": install,
    "journalctl": lambda _: 0,
    "lsinitramfs": lambda words: real(["cat", *words]),
    "mv": move,
    "runuser": runuser,
    "ssh-keygen": make_key,
    "sshd": lambda _: 0,
    "systemctl": systemctl,
    "update-initramfs": build,
    "useradd": useradd,
}


def is_in(file, call):
    """Args:
        file: fails for commands that fail, cut for those that end the connection.
        call: name and arguments of a command.

    Returns:
        True when a line of the file fits: begin, parts and end with | between them.
    """
    for line in rights.lines(f"{STAND}/{file}"):
        parts = line.split("|")
        inside = all(part in call for part in parts)
        if inside and call.startswith(parts[0]) and call.endswith(parts[-1]):
            return True
    return False


def main():
    """Returns:
        Exit status of the command the starting link is named after.
    """
    name, words = os.path.basename(sys.argv[0]), sys.argv[1:]
    call = " ".join([name, *words])
    with open(f"{STAND}/calls", "a", encoding="utf-8") as calls:
        calls.write(f"{call}\n")
    if is_in("fails", call):
        return refuse(f"{name}: No space left on device")
    status = COMMANDS[name](words)
    if is_in("cut", call):
        os.kill(os.getppid(), signal.SIGHUP)
    return status


if __name__ == "__main__":
    sys.exit(main())
