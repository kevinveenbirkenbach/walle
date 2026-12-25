import importlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.append("/opt/data/skills/charter/care/walle-mastodon-reshare/scripts")

thought = importlib.import_module("post_thought")
STATE = Path("/opt/data/private/daily-topic.json")
JOBS = Path("/opt/data/cron/jobs.json")
OUTPUT = Path("/opt/data/cron/output")
WRITER = "Walle day topic"
ANSWER = re.compile(r"^TOPIC (\d+)\n+(.+)$", re.DOTALL)
LONGEST = 400
SHORTEST = 280


def writer_folder() -> Path:
    jobs = json.loads(JOBS.read_text())["jobs"]
    return OUTPUT / next(job["id"] for job in jobs if job["name"] == WRITER)


def compose(answer: str, candidates: list[dict]) -> str:
    """Args:
        answer: `TOPIC n`, then the text of the model.
        candidates: the topics the model could choose from; the link comes from here, never from the model.

    Returns:
        The finished post.

    Raises:
        ValueError: the answer must not be published.
    """
    match = ANSWER.match(answer.strip())
    if not match or not 1 <= int(match[1]) <= len(candidates):
        raise ValueError("no valid topic")
    text = match[2].strip()
    if not SHORTEST <= len(text) <= LONGEST:
        raise ValueError(f"{len(text)} characters")
    if not text.endswith(thought.SIGNATURE):
        raise ValueError("the signature is missing")
    if thought.CODE_LEFTOVER.search(text) or re.search(r"https?://|www\.|[@#]\w", text):
        raise ValueError("holds code, a link, a mention or a tag")
    return f"{text}\n\n{candidates[int(match[1]) - 1]['link']}"


def publish(client, text: str, topic: dict) -> str:
    link = text.rsplit("\n", 1)[1]
    path = f"v1/accounts/{thought.ACCOUNT}/statuses"
    recent = client.get(path, limit=40, exclude_reblogs="true", exclude_replies="true")
    if any(link in status["content"] for status in recent):
        return "skip: posted before"
    key = f"walle-day-{topic['day']}-{topic['kind']}"
    return client.post("v1/statuses", key, {"status": text, "visibility": "public", "language": "en"})["url"]


def main() -> int:
    answer = thought.newest_draft(writer_folder(), time.time())
    if answer is None:
        return 0
    topic = json.loads(STATE.read_text())
    login = thought.mastodon_login
    try:
        if topic["day"] != datetime.now(timezone.utc).date().isoformat():
            raise ValueError("the topic is not from today")
        publish(login.connect(), compose(answer, topic["candidates"]), topic)
    except (ValueError, login.api.ApiError, login.LoginError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
