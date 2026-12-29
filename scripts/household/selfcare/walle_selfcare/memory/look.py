from walle_selfcare.memory import option, table, use, words
from walle_selfcare.memory.programs import Programs

TOPIC = "memory limits"
TOLD = "limits told"
SEEN = "limits seen"
DAY = 86400
WEEK = 7 * DAY


def agrees(one):
    """Args:
        one: a program that runs, with the limits the kernel holds for it.

    Returns:
        True when they are the ones of the table. A box may also have less: its number stands in the inventory,
        and a smaller one there is the wish of the owner.
    """
    if one.row.kind == table.BOX:
        return None not in one.limits and max(one.limits) <= one.row.limit_mib
    return set(one.limits) == {one.row.limit_mib}


def is_smaller(one):
    """Args:
        one: a program that runs, with the limits the kernel holds for it.

    Returns:
        True for a box that has less than the table says.
    """
    return one.row.kind == table.BOX and agrees(one) and max(one.limits) < one.row.limit_mib


def sentence(place, store, boot, seen):
    """Args:
        place: holds root of this Pi.
        store: the open value file.
        boot: id of the present start.
        seen: what use.look returned.

    Returns:
        Whether the limits work, in one sentence, and True when a program runs with a limit that
        does not agree with the table.
    """
    text = option.sentence(place.root, store, boot)
    wrong = [one for one in seen if not agrees(one)]
    if text == option.WORKS and wrong:
        return words.differs(wrong), True
    return text, False


class Look:
    def __init__(self, place, store, topics, boot):
        """Args:
            place: holds root, instance and project of this Pi.
            store: the open value file.
            topics: the messages to the owner.
            boot: id of the present start.
        """
        self.place = place
        self.store = store
        self.topics = topics
        self.boot = boot
        self.sentence = None
        self.programs = Programs(self)

    def run(self):
        seen = use.look(self.place)
        if self.store.get(option.WRITTEN) is None:
            self.store.put(option.WRITTEN, self.boot)
        self.sentence, wrong = sentence(self.place, self.store, self.boot, seen)
        rest = WEEK if wrong else DAY
        before = self.store.get(SEEN)
        self.store.put(SEEN, self.sentence)
        if not wrong or before == self.sentence:
            self.repeat(rest)
        self.programs.run(seen)

    def repeat(self, rest):
        """Args:
            rest: seconds until the owner hears the same trouble again. That all works again he hears once.
        """
        if self.sentence in (option.WAITS, option.UNDONE):
            self.store.put(TOLD, self.sentence)
            return
        good = self.sentence == option.WORKS
        if good and self.store.get(TOLD) in (None, option.WORKS):
            return
        if self.topics.once(TOPIC, self.sentence, 0 if good else rest):
            self.store.put(TOLD, self.sentence)
