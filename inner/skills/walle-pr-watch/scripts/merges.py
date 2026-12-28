import argparse
from pathlib import Path

from pr_watch import spooled


def tell(path, heading):
    with spooled(path) as waiting:
        if waiting:
            print("\n".join([heading, *waiting]), flush=True)
            waiting.clear()


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--merged", type=Path, required=True)
    parser.add_argument("--heading", required=True)
    args = parser.parse_args(argv)
    tell(args.merged, args.heading)


if __name__ == "__main__":
    main(None)
