import re

LONGEST_TITLE, LONGEST_BODY = 256, 60000
MARK = "A program without AI sent it"
TESTED, MEASURED = "tested:", "measured:"
TRAILER = re.compile(r"(?:Co-Authored-By|Signed-off-by|Claude-Session|Model|Tested|Measured): ", re.IGNORECASE)
MENTION = re.compile(r"(?<![\w`])@(?=\w)")


def tagged(commits, tag):
    rows = [line.strip() for _, body in commits for line in body.splitlines()]
    return [f"- {row[len(tag):].strip()}" for row in rows if row.lower().startswith(tag)]


def story(commits):
    """
    Args:
        commits: Subject and body of every commit, the oldest first.

    Returns:
        What they say about the change, without their trailers.
    """
    parts = []
    for subject, body in commits:
        if len(commits) > 1:
            parts.append(f"**{subject}**")
        text = "\n".join(line for line in body.splitlines() if not TRAILER.match(line)).strip()
        if text:
            parts.append(text)
    return parts if parts else [commits[0][0]]


def pull_text(commits, head, since, sentence):
    """
    Args:
        commits: Subject and body of every commit, the oldest first.
        head: The newest commit.
        since: Since when it runs at home without a fault.
        sentence: Who wrote the change and who read it, as the second reader says it.

    Returns:
        Title and text of the pull request.
    """
    tested = [
        f"- GitHub Actions is green on commit {head}.",
        f"- It has run at home since {since:%Y-%m-%d}, more than 24 hours without a fault.",
        *tagged(commits, TESTED),
    ]
    measured = tagged(commits, MEASURED)
    parts = ["## What changes", *story(commits), "## How it was tested", "\n".join(tested)]
    if measured:
        parts += ["## Measured", "\n".join(measured)]
    text = MENTION.sub("@\u200b", "\n\n".join(parts))[:LONGEST_BODY]
    title = MENTION.sub("@\u200b", commits[0][0])[:LONGEST_TITLE]
    return {"title": title, "body": f"{text}\n\n{sentence} {MARK} for commit {head}."}


def is_own(pull):
    return MARK in str(pull["body"])


def is_older(pull, head):
    """
    Args:
        pull: A pull request.
        head: A commit.

    Returns:
        Whether this program wrote its text, but for another commit.
    """
    return is_own(pull) and head not in pull["body"]
