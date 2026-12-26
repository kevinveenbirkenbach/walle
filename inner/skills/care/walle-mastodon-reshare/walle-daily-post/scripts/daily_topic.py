import html
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

STATE = Path("/opt/data/private/daily-topic.json")
AGENT = {"User-Agent": "walle-agent/1.0 (https://microblog.veen.world/@walle)"}
WIKIPEDIA = "https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/"
UN_DAYS = "https://www.un.org/en/observances/list-days-weeks"
UN_ROW = re.compile(
    r'views-field-title">\s*<span class="field-content"><a href="(https://[^"]+)">(.*?)</a>'
    r'.*?content="\d{4}-(\d\d-\d\d)T',
    re.DOTALL,
)
NOON = 12
MOST = 8


def fetch(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=40) as response:
        return response.read(3_000_000).decode("utf-8", "replace")


def plain(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def wikipedia(kind: str, day: date) -> list[dict]:
    found = []
    for entry in json.loads(fetch(f"{WIKIPEDIA}{kind}/{day:%m/%d}"))[kind]:
        if entry.get("pages"):
            year = f"{entry['year']}: " if "year" in entry else ""
            link = entry["pages"][0]["content_urls"]["desktop"]["page"]
            found.append({"text": year + plain(entry["text"]), "link": link})
    return found


def un_days(day: date) -> list[dict]:
    rows = UN_ROW.findall(fetch(UN_DAYS))
    return [{"text": "UN day: " + plain(name), "link": link} for link, name, when in rows if when == f"{day:%m-%d}"]


def topics(day: date, hour: int) -> dict:
    """Returns:
        The kind of the post and its candidates: a UN day or a holiday before noon, history after it.
    """
    if hour < NOON:
        return {"kind": "observance", "candidates": (un_days(day) or wikipedia("holidays", day))[:MOST]}
    return {"kind": "history", "candidates": wikipedia("selected", day)[:MOST]}


def main() -> int:
    now = datetime.now(timezone.utc)
    found = {"day": now.date().isoformat(), **topics(now.date(), now.hour)}
    if "--show" not in sys.argv:
        STATE.write_text(json.dumps(found, ensure_ascii=False))
    if not found["candidates"]:
        print(json.dumps({"wakeAgent": False}))
        return 0
    lines = [f"{number}. {entry['text']}" for number, entry in enumerate(found["candidates"], 1)]
    print("\n".join([f"Kind: {found['kind']}. Date: {found['day']}.", *lines]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
