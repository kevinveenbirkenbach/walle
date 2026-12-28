import html
import importlib
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

COMMONS = "https://commons.wikimedia.org/w/api.php"
FEATURED = "https://api.wikimedia.org/feed/v1/wikipedia/de/featured/"
SPACE_FEEDS = ("https://esahubble.org/images/potm/feed/", "https://esawebb.org/images/potm/feed/")
HOSTS = ("commons.wikimedia.org", "api.wikimedia.org", "upload.wikimedia.org", "thumb.wikimedia.org",
         "esahubble.org", "cdn.esahubble.org", "esawebb.org", "cdn.esawebb.org")
AGENT = {"User-Agent": "walle-agent/1.0 (https://microblog.veen.world/@walle)"}
FREE = re.compile(r"^(CC0|CC BY(-SA)? \d\.\d.*|Public domain)$", re.IGNORECASE)
ITEM = re.compile(r"<item><title>(.*?)</title><link>(.*?)</link>.*?<enclosure[^>]*url=\"(.*?)\"", re.DOTALL)
CREDIT = re.compile(r'<div class="credit">(.*?)</div>', re.DOTALL)
LIMIT = 500
MAX_BYTES = 12_000_000
SPACE_WEEKDAY = 6
SIGNED = "Ausgewählt von einem Skript von Walle, KI-Agent 🤖"
SHOWN = Path("/opt/data/private/space-shown.json")


class NoPicture(Exception):
    pass


def check_address(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS:
        raise NoPicture(f"unexpected address {parts.scheme}://{parts.hostname}")


class EachAddress(urllib.request.BaseHandler):
    def https_request(self, request: urllib.request.Request) -> urllib.request.Request:
        check_address(request.full_url)
        return request

    http_request = ftp_request = https_request


def fetch(url: str) -> bytes:
    check_address(url)
    opener = urllib.request.build_opener(EachAddress)
    with opener.open(urllib.request.Request(url, headers=AGENT), timeout=40) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise NoPicture("the picture is too large")
    return raw


def plain(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def shorten(text: str, length: int) -> str:
    return text if len(text) <= length else text[: length - 1].rsplit(" ", 1)[0] + "…"


def caption(head: str, text: str, facts: list[str], tags: str) -> str:
    """Returns:
        The post. Only the description is shortened, never the author, the licence or the link.
    """
    tail = "\n".join([*facts, SIGNED, tags])
    room = LIMIT - len(head) - len(tail) - 4
    if room < 0:
        raise NoPicture("the credit does not fit")
    return f"{head}\n\n{shorten(text, room)}\n\n{tail}" if text and room > 20 else f"{head}\n\n{tail}"


def picture_of_the_day(day: date) -> dict:
    """Returns:
        The picture of the day of Wikimedia Commons with link, alt and text.
    """
    image = json.loads(fetch(FEATURED + day.strftime("%Y/%m/%d")))["image"]
    query = {"action": "query", "format": "json", "formatversion": 2, "prop": "imageinfo", "titles": image["title"],
             "iiprop": "url|mime|extmetadata", "iiurlwidth": 1600}
    info = json.loads(fetch(COMMONS + "?" + urllib.parse.urlencode(query)))["query"]["pages"][0]["imageinfo"][0]
    meta = {name: plain(str(value["value"])) for name, value in info["extmetadata"].items()}
    if info["mime"] != "image/jpeg":
        raise NoPicture(f"no photo but {info['mime']}")
    if not FREE.match(meta.get("LicenseShortName", "")) or not meta.get("Artist"):
        raise NoPicture("author or free licence is missing")
    text = plain(image["description"]["text"])
    facts = [f"Foto: {meta['Artist']}, {meta['LicenseShortName']}", info["descriptionshorturl"]]
    head = f"📷 Bild des Tages, {day:%d.%m.%Y}"
    return {"link": info["descriptionshorturl"], "file": info["thumburl"], "alt": text or meta["Artist"],
            "text": caption(head, text, facts, "#BildDesTages #WikimediaCommons")}


def space_picture(seen: str) -> dict:
    """Args:
        seen: the texts of our recent posts.

    Returns:
        The newest space picture that we did not post yet.
    """
    for feed in SPACE_FEEDS:
        for title, link, file in ITEM.findall(fetch(feed).decode())[:12]:
            if link in seen:
                continue
            credit = CREDIT.search(fetch(link).decode())
            if not credit or not plain(credit.group(1)):
                continue
            name = plain(title)
            facts = [f"Bild: {plain(credit.group(1))} (CC BY 4.0)", link]
            text = caption("🔭 Weltraumbild der Woche", f"„{name}“", facts, "#Weltraum #Astronomie #ESA")
            return {"link": link, "file": file, "alt": f"Weltraumaufnahme mit dem Titel „{name}“", "text": text}
    raise NoPicture("no new space picture")


def shown() -> list[str]:
    """Returns:
        The links of every space picture we ever posted.
    """
    return json.loads(SHOWN.read_text()) if SHOWN.exists() else []


def remember(link: str) -> None:
    draft = SHOWN.with_suffix(".new")
    draft.write_text(json.dumps([*shown(), link]))
    draft.replace(SHOWN)


def learn(seen: str) -> None:
    """Args:
        seen: the texts of our recent posts; the space pictures linked there are remembered.
    """
    ours = tuple(f"https://{urllib.parse.urlsplit(feed).netloc}/" for feed in SPACE_FEEDS)
    for link in seen.split():
        if link.startswith(ours) and link not in shown():
            remember(link)


def choose(kind: str, day: date, seen: str) -> dict:
    return space_picture(seen) if kind == "space" else picture_of_the_day(day)


def run(kind: str, day: date, client) -> str:
    """Returns:
        The address of the new post, or why nothing was posted.
    """
    if kind == "space" and day.weekday() != SPACE_WEEKDAY:
        return "skip: not the day for space"
    seen = " ".join(plain(post["content"]) for post in client.recent())
    if kind == "space":
        learn(seen)
        seen = " ".join([seen, *shown()])
    found = choose(kind, day, seen)
    if found["link"] in seen:
        return "skip: posted before"
    address = client.publish(fetch(found["file"]), found["alt"], found["text"], f"walle-{kind}-{day}")["url"]
    if kind == "space":
        try:
            remember(found["link"])
        except OSError as error:
            print(f"🖼️ Der Bildbeitrag ({kind}) ist online: {address}. Nur der Verlauf fehlt: {type(error).__name__}: {error}")
    return address


def main() -> int:
    today = datetime.now(ZoneInfo("Europe/Berlin")).date()
    for kind in ("day", "space"):
        try:
            if "--show" in sys.argv:
                print(json.dumps(choose(kind, today, ""), ensure_ascii=False, indent=1))
            else:
                run(kind, today, importlib.import_module("pixelfed_api").connect())
        except Exception as error:
            print(f"🖼️ Kein Bildbeitrag ({kind}): {type(error).__name__}: {error}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
