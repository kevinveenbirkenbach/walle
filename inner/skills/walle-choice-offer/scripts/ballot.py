import re

from matrix_room import MatrixError

OWN_WORDS = "\U0001f4ac"
VARIANT = "\ufe0f"
KEYCAP = "\u20e3"
OFFER = re.compile(rf"[\s*_-]*(?:([1-9]){VARIANT}?{KEYCAP}|{OWN_WORDS})")
FEWEST = 3


class Unfit(Exception):
    pass


def plain(emoji):
    return emoji.replace(VARIANT, "")


def offers(body):
    """Args:
        body: text of the question.

    Returns:
        Each offered emoji with its line, in the order of the text.

    Raises:
        Unfit: the lines are not 1, 2 and so on with the speech bubble at the end.
    """
    found = []
    for line in body.splitlines():
        start = OFFER.match(line)
        if start:
            found.append((f"{start[1]}{VARIANT}{KEYCAP}" if start[1] else OWN_WORDS, line.strip()))
    wanted = [f"{number}{VARIANT}{KEYCAP}" for number in range(1, len(found))] + [OWN_WORDS]
    if len(found) < FEWEST or [emoji for emoji, _ in found] != wanted:
        raise Unfit("the question needs one line each for 1, 2 and so on, and the speech bubble in the last one")
    return dict(found)


def is_removed(event):
    return "redacted_because" in (event.get("unsigned") or {}) or not event.get("content")


def relation_of(event):
    relation = event["content"].get("m.relates_to")
    return relation if isinstance(relation, dict) else {}


def is_mark(event, question):
    if event.get("type") != "m.reaction" or is_removed(event):
        return False
    relation = relation_of(event)
    is_ours = relation.get("rel_type") == "m.annotation" and relation.get("event_id") == question
    return is_ours and isinstance(relation.get("key"), str)


def marks(client, room, question):
    """Args:
        client: the matrix_room.Client.
        room: ID of the room.
        question: ID of the question.

    Returns:
        Pairs of person and emoji that stand on the question now. A removed reaction is not among them.
    """
    found = client.relations(room, question, "m.annotation/m.reaction")
    return {(each["sender"], plain(relation_of(each)["key"])) for each in found if is_mark(each, question)}


def is_edited(client, room, question, author):
    found = client.relations(room, question, "m.replace")
    return any(each["sender"] == author and not is_removed(each) for each in found)


def read_question(client, room, question, me):
    event = client.event(room, question)
    if event.get("sender") != me or event.get("type") != "m.room.message" or is_removed(event):
        raise Unfit("this is no readable message of your own")
    if relation_of(event).get("rel_type") == "m.replace" or is_edited(client, room, question, me):
        raise Unfit("this question was edited; ask it again in a new message")
    return offers(str(event["content"].get("body")))


def attach(client, room, question, me):
    """Args:
        client: the matrix_room.Client.
        room: ID of the room.
        question: ID of the question.
        me: Matrix ID of the account that asks and that the key belongs to.

    Returns:
        The offers of the question. Each emoji stands on it, read back from the server.

    Raises:
        Unfit: the message is not a question of your own.
        MatrixError: an emoji is missing afterwards.
    """
    offered = read_question(client, room, question, me)
    there = marks(client, room, question)
    for emoji in offered:
        if (me, plain(emoji)) not in there:
            client.react(room, question, emoji)
    there = marks(client, room, question)
    missing = [emoji for emoji in offered if (me, plain(emoji)) not in there]
    if missing:
        raise MatrixError(f"{len(missing)} emojis are not on the question; run the same command again")
    return offered


def answer(client, record):
    """Args:
        client: the matrix_room.Client.
        record: the question as it was asked.

    Returns:
        The status and the emojis of the person who was asked. Nobody else counts, least of all your own emojis.
    """
    room, question = record["room"], record["event"]
    if is_removed(client.event(room, question)):
        return {"status": "gone", "emojis": []}
    if is_edited(client, room, question, record["me"]):
        return {"status": "edited", "emojis": []}
    there = marks(client, room, question)
    chosen = [emoji for emoji in record["offers"] if (record["respondent"], plain(emoji)) in there]
    if len(chosen) > 1:
        return {"status": "conflict", "emojis": chosen}
    if not chosen:
        return {"status": "open", "emojis": []}
    return {"status": "own_words" if chosen == [OWN_WORDS] else "chosen", "emojis": chosen}
