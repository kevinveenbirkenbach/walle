from collections import Counter
from urllib.parse import quote, urlencode

import remote

VARIANT = "\ufe0f"


class Room:
    def __init__(self, room, seconds):
        server = remote.setting("MATRIX_HOMESERVER").rstrip("/")
        self.base = f"{server}/_matrix/client/v3/rooms/{quote(room, safe='')}"
        self.key = remote.setting("MATRIX_ACCESS_TOKEN")
        self.seconds = seconds

    def read(self, path):
        return remote.answer_to(f"{self.base}/{path}", self.key, None, self.seconds)

    def events(self, since, pages):
        """Args:
            since: seconds; older events are left out.
            pages: most pages to read.

        Returns:
            The events of the room, newest first.

        Raises:
            Unread: there are more pages, so that nobody takes half of the day for all of it.
        """
        found, query = [], {"dir": "b", "limit": 100}
        for _ in range(pages):
            page = self.read(f"messages?{urlencode(query)}")
            fresh = [event for event in page["chunk"] if event["origin_server_ts"] / 1000 >= since]
            found += fresh
            if len(fresh) < len(page["chunk"]) or not page.get("end"):
                return found
            query["from"] = page["end"]
        raise remote.Unread("the room has too many events")

    def sender(self, event):
        return self.read(f"event/{quote(event, safe='')}")["sender"]


def reaction(event, person):
    """Args:
        event: an event of the room.
        person: whose reactions count.

    Returns:
        The message it belongs to and the emoji, or None. A phone adds a sign to the emoji that nobody sees.
    """
    if event["type"] != "m.reaction" or event["sender"] != person:
        return None
    about = event["content"].get("m.relates_to")
    return (about["event_id"], about["key"].replace(VARIANT, "")) if about else None


def side_of(emoji, rules):
    if emoji in rules["up"]:
        return "up"
    return "down" if emoji in rules["down"] else None


def count(chat, since, rules):
    """Args:
        chat: room and operator of the private file.
        since: seconds; older reactions are left out.
        rules: the settings of the thumbs.

    Returns:
        How many reactions of the operator to messages of Walle praise and correct.

    Raises:
        Unread: the room could not be read.
    """
    room, me = Room(chat["room"], rules["seconds"]), remote.setting("MATRIX_USER_ID")
    try:
        events = room.events(since, rules["pages"])
        senders = {event["event_id"]: event["sender"] for event in events}
        found = Counter()
        for about, emoji in filter(None, (reaction(event, chat["operator"]) for event in events)):
            side = side_of(emoji, rules)
            if side and (senders[about] if about in senders else room.sender(about)) == me:
                found[side] += 1
    except (KeyError, TypeError, AttributeError):
        raise remote.Unread("the room has an unknown form") from None
    return {"up": found["up"], "down": found["down"]}
