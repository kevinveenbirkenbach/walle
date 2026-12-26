import os

ROOT = ("root", "root")
PASSES_GROUP_ON = 0o2000


def lines(path):
    """Args:
        path: text file.

    Returns:
        Its lines.
    """
    with open(path, encoding="utf-8") as file:
        return file.read().splitlines()


def owners(stand):
    """Args:
        stand: folder with the made-up machine.

    Returns:
        Path to its owner and group, for everything that was given to somebody.
    """
    entries = map(str.split, lines(f"{stand}/owners"))
    return {path: (owner, group) for path, owner, group in entries}


def keep(stand, table):
    """Args:
        stand: folder with the made-up machine.
        table: as returned by owners.
    """
    entries = [f"{path} {owner} {group}\n" for path, (owner, group) in table.items()]
    with open(f"{stand}/owners", "w", encoding="utf-8") as file:
        file.writelines(entries)


def may(stand, account, path, bit):
    """Args:
        stand: folder with the made-up machine.
        account: a user who is in no group but his own.
        path: file or folder of that machine.
        bit: 4 to read, 2 to write, 1 to enter.

    Returns:
        True when he may, with regard to every folder above it. What somebody puts into a
        folder that passes its group on counts as written by the owner of that folder.
    """
    if path == stand:
        return True
    table, folder = owners(stand), os.path.dirname(path)
    given = path if path in table else folder
    passes_on = given == path or os.stat(folder).st_mode & PASSES_GROUP_ON
    owner, group = table[given] if passes_on and given in table else ROOT
    shift = 6 if owner == account else 3 if group == account else 0
    here = os.stat(path).st_mode >> shift & bit
    return bool(here) and may(stand, account, folder, 1)
