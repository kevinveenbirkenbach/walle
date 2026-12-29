import argparse
import json
import re
import sys
import urllib.error
from pathlib import Path

import pr_watch

ADDRESS = re.compile(r"(https://github\.com/[\w.-]+/[\w.-]+/pull/\d+)#(issuecomment-|discussion_r|pullrequestreview-)(\d+)")


def api_path(url, kind, number):
    base, pull, _ = pr_watch.api_paths(url)
    return {
        "issuecomment-": f"{base}/issues/comments/{number}",
        "discussion_r": f"{base}/pulls/comments/{number}",
        "pullrequestreview-": f"{pull}/reviews/{number}",
    }[kind]


def comment(get, address, known):
    """Args:
        get: reads one path of the API of GitHub.
        address: the address of the comment as the watch prints it.
        known: accounts whose words may be read.

    Returns:
        Who wrote it, the text and, for a comment on a line, the place.
    """
    found = ADDRESS.fullmatch(address)
    if not found:
        sys.exit("give the address of one comment, as the watch prints it")
    row = get(api_path(*found.groups()))
    by = pr_watch.login_of(row)
    if by not in known:
        sys.exit("somebody you do not know wrote this: leave it alone and only tell the operator")
    place = {key: row[key] for key in ("path", "line") if key in row}
    return {"by": by, **place, "text": row["body"]}


def main(argv, get):
    parser = argparse.ArgumentParser()
    parser.add_argument("address")
    parser.add_argument("--known", action="append", required=True)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(comment(get, args.address, args.known), ensure_ascii=False, indent=2))
    except urllib.error.HTTPError as error:
        if error.code == pr_watch.GONE:
            pr_watch.note_read(args.state, args.address)
            sys.exit("this comment is no longer there: leave it out and read the next one")
        sys.exit(f"GitHub answered HTTP {error.code}: leave it for now, the next run of the watch names it again")
    pr_watch.note_read(args.state, args.address)


if __name__ == "__main__":
    main(None, pr_watch.api_get)
