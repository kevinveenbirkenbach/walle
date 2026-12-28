import argparse
import json
import re
import sys
import urllib.error

import pr_watch

PULL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
MAINTAINERS = {"OWNER", "MEMBER", "COLLABORATOR"}
SHOWN = 5
LONGEST = 600


def statement(kind, time, row):
    return {
        "kind": kind,
        "by": pr_watch.login_of(row),
        "role": row["author_association"],
        "at": time,
        "link": row["html_url"],
        "text": (row["body"] or "")[:LONGEST],
    }


def statements(timeline, inline):
    said = [statement("comment", row["created_at"], row) for row in timeline if row["event"] == "commented"]
    said += [statement("line comment", row["created_at"], row) for row in inline]
    for row in timeline:
        if row["event"] == "reviewed" and (row["body"] or row["state"].lower() == "changes_requested"):
            said.append(statement(f"review: {row['state'].lower()}", row["submitted_at"], row))
    return sorted(said, key=lambda each: each["at"])


def closer(timeline):
    actors = [row["actor"] for row in timeline if row["event"] == "closed"]
    return pr_watch.login_of({"user": actors[-1]}) if actors else "unknown"


def references(timeline, url):
    repository = url.rsplit("/", 2)[0] + "/"
    found = [row["source"]["issue"]["html_url"] for row in timeline if row["event"] == "cross-referenced"]
    return [address for address in dict.fromkeys(found) if address.startswith(repository)][-SHOWN:]


def weighed(said, author, closed_by):
    others = [each for each in said if each["by"] != author]
    heard = [each for each in others if each["role"] in MAINTAINERS]
    own = [each for each in said if each["by"] == author] if closed_by == author else []
    shown = sorted(heard + own, key=lambda each: each["at"])
    return {
        "reason": "read the statements" if shown else "unknown",
        "statements": shown[-SHOWN:],
        "earlier_statements": len(shown[:-SHOWN]),
        "comments_of_strangers": len(others) - len(heard),
    }


def evidence(get, url):
    _, path, issue = pr_watch.api_paths(url)
    pull = get(path)
    facts = {"pull": url, "state": pull["state"], "merged": pull["merged"]}
    if pull["state"] != "closed" or pull["merged"]:
        return facts
    timeline = pr_watch.every_row(get, f"{issue}/timeline", list)
    said = statements(timeline, pr_watch.every_row(get, f"{path}/comments", list))
    author, closed_by = pr_watch.login_of(pull), closer(timeline)
    return facts | weighed(said, author, closed_by) | {
        "closed_at": pull["closed_at"],
        "closed_by": closed_by,
        "closed_by_author": closed_by == author,
        "references": references(timeline, url),
    }


def main(argv, get):
    parser = argparse.ArgumentParser()
    parser.add_argument("pull")
    args = parser.parse_args(argv)
    if not PULL.fullmatch(args.pull):
        sys.exit("give the address of a pull request: https://github.com/owner/name/pull/7")
    try:
        print(json.dumps(evidence(get, args.pull), ensure_ascii=False, indent=2))
    except urllib.error.HTTPError as error:
        sys.exit(f"GitHub answered HTTP {error.code}: call the reason unknown, or run this again in an hour")


if __name__ == "__main__":
    main(None, pr_watch.api_get)
