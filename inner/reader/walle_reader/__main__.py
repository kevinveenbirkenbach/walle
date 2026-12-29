import argparse
import json
import sys
import time
from pathlib import Path

from walle_reader import table, ways
from walle_reader.change import Ask, AskError
from walle_reader.door import Door
from walle_reader.store import Store


def words(argv):
    """Args:
        argv: the arguments of the command.

    Returns:
        They, read.
    """
    parser = argparse.ArgumentParser(prog="walle_reader")
    parser.add_argument("tables", type=Path, help="folder with models.toml and settings.toml")
    tasks = parser.add_subparsers(dest="task", required=True)
    read = tasks.add_parser("read", help="say whether one change may go out: go, wait or repair")
    read.add_argument("--repo", required=True, help="folder of a clone that holds both commits")
    read.add_argument("--base", required=True, help="newest commit of the project it goes to")
    read.add_argument("--commit", required=True, help="newest commit of the change")
    read.add_argument("--name", required=True, help="name of the change that stays when it is mended")
    read.add_argument("--purpose", required=True, help="one sentence that says what it is for")
    tasks.add_parser("report", help="one line for each change that waits")
    again = tasks.add_parser("again", help="let a change be mended and read again after its last repair")
    again.add_argument("name")
    return parser.parse_args(argv)


def work(args):
    """Args:
        args: the read arguments.

    Raises:
        AskError: the ask is wrong.
        SettingsError: something is not set up.
    """
    tables = table.load(args.tables)
    store = Store(tables.settings.store)
    try:
        door = Door(store, tables, ways.say, int(time.time()))
        if args.task == "read":
            ask = Ask(args.repo, args.base, args.commit, args.name, args.purpose)
            print(json.dumps(door.read(ask).raw(), ensure_ascii=False))
        elif args.task == "report":
            print("".join(f"{line}\n" for line in door.report()), end="")
        else:
            store.again(args.name)
    finally:
        store.close()


def main():
    try:
        work(words(sys.argv[1:]))
    except (AskError, table.SettingsError) as error:
        sys.exit(f"FAIL: {error}; see inner/reader/README.md")


if __name__ == "__main__":
    main()
