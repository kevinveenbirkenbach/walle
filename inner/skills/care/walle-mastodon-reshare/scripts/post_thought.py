import html
import importlib
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.append("/opt/data/skills/charter/care/walle-mastodon-login/scripts")

mastodon_login = importlib.import_module("mastodon_login")

ACCOUNT = mastodon_login.api.ACCOUNT
SIGNATURE = "\u2014 Walle, AI agent 🤖"
LIMIT = 240
SHORTEST = 40
CODE_LEFTOVER = re.compile(r"JSON\.|=>|\$\{|\{\{|\}\}|[{}<>`\\]|\bDRAFT\b|\bundefined\b|\bfunction\b|\bconst\b|\[object|^\s*\+|\+\s*$|\(\)")

RESPONSE = "\n## Response\n"
OUTPUT = Path("/opt/data/cron/output/5486c3827411")
MAX_AGE = 30 * 60
MIN_GAP = 55 * 60


def problems(text: str) -> list[str]:
    """Returns:
        Why this text must not be published; empty when it may.
    """
    found = []
    if not text.endswith(SIGNATURE):
        found.append("the signature is missing")
    if len(text) > LIMIT:
        found.append(f"longer than {LIMIT} characters")
    thought = text.removesuffix(SIGNATURE).strip()
    if len(thought) < SHORTEST or len(thought.split()) < 6:
        found.append("too short for a thought")
    if CODE_LEFTOVER.search(thought):
        found.append("looks like code")
    if re.search(r"https?://|www\.|[@#]\w", thought):
        found.append("holds a link, a mention or a tag")
    if "\n" in text:
        found.append("more than one paragraph")
    return found


def newest_draft(folder: Path, now: float) -> str | None:
    """Args:
        folder: the outputs of the cron job that writes the thought.
        now: seconds since the epoch.

    Returns:
        The answer of the newest run, None when it is old or silent.
    """
    path = max(folder.glob("*.md"), key=lambda file: file.stat().st_mtime, default=None)
    if path is None or now - path.stat().st_mtime > MAX_AGE:
        return None
    text = path.read_text(encoding="utf-8").rpartition(RESPONSE)[2].strip()
    return None if text == "[SILENT]" else text


def plain(markup: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", markup))


def publish(client, text: str, now: float) -> str:
    """Args:
        client: the checked Mastodon client.
        text: the post; refused with a ValueError when it breaks a rule.
        now: seconds since the epoch; one hour publishes at most one post.

    Returns:
        The address of the new post, or why it was skipped.
    """
    if found := problems(text):
        raise ValueError("; ".join(found))
    recent = client.get(f"v1/accounts/{ACCOUNT}/statuses", limit=20, exclude_reblogs="true", exclude_replies="true")
    if any(plain(status["content"]) == text for status in recent):
        return "skip: duplicate"
    if any(now - datetime.fromisoformat(status["created_at"]).timestamp() < MIN_GAP for status in recent):
        return "skip: too soon"
    key = "walle-thought-" + time.strftime("%Y%m%d%H", time.gmtime(now))
    return client.post("v1/statuses", key, {"status": text, "visibility": "public", "language": "en"})["url"]


def main() -> int:
    text = newest_draft(OUTPUT, time.time())
    if text is None:
        return 0
    try:
        publish(mastodon_login.connect(), text, time.time())
    except (ValueError, mastodon_login.api.ApiError, mastodon_login.LoginError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
