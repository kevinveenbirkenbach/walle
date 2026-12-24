import sys
import threading
import time

from walle_common import Trouble, tell

from . import closing, devices, guest, shared

TICK = 1
LOOK = 20
QUIET = 900
MOST_LETTERS = 3000


def log(problems):
    print("; ".join(problems), file=sys.stderr, flush=True)


def readable(problems):
    """
    Args:
        problems: what is open; the names in it can come from the box, so they may be endless or no proper text.

    Returns:
        One line that every chat takes.
    """
    line = "".join(char if char.isprintable() else "?" for char in "; ".join(problems))
    if len(line) <= MOST_LETTERS:
        return f"{line}."
    return f"{line[:MOST_LETTERS]} ... These are {len(problems)} points in all; sudo walle-guest status names them."


def tighten(settings):
    """
    Args:
        settings: the Settings; guest mode is on and the lock is held.

    Returns:
        What did not close, one text each.
    """
    problems = []
    for step in (shared.close_ears, shared.announce, devices.shut):
        guest.attempt(problems, step, settings)
    if guest.attempt(problems, guest.outdated, settings):
        guest.attempt(problems, guest.persist, settings)
    return problems


def let_go(settings):
    """
    Args:
        settings: the Settings; guest mode is off and the lock is held.

    Returns:
        True while a service still waits for the mute button.
    """
    if not settings.later_file.exists():
        return False
    if settings.mute.exists():
        return True
    problems = []
    guest.attempt(problems, closing.start, settings, guest.waiting(settings))
    settings.later_file.unlink()
    if shared.read_state(settings.state).get("by") == shared.NAME:
        guest.attempt(problems, shared.put, settings.state, shared.state_text("idle", shared.now()), shared.READABLE)
    if problems:
        log(problems)
    return False


class Keeper:
    def __init__(self, settings, trouble):
        """
        Args:
            settings: the Settings.
            trouble: what is wrong with the config, for the household, or None.
        """
        self.settings = settings
        self.trouble = trouble
        self.looked = None
        self.told = None
        self.known = set()
        self.sending = None

    def due(self):
        now = time.monotonic()
        if self.looked is not None and now - self.looked < LOOK:
            return False
        self.looked = now
        return True

    def look(self, problems):
        """
        Args:
            problems: what did not close; a broken config comes before it, because a long message loses its end, and what else is open behind it.
        """
        settings = self.settings
        if settings.keep_file.exists() and any(map(closing.takes_memories, settings.memory_dirs)):
            guest.attempt(problems, guest.remember, settings)
            guest.attempt(problems, guest.close_memory, settings)
        if seen := guest.attempt(problems, guest.scan, settings):
            problems += guest.leaks(settings, *seen)
        if self.trouble:
            problems.insert(0, self.trouble)

    def warn(self, problems):
        """
        Args:
            problems: what is open although guest mode is on; the household reads it once, at most one message in a quarter of an hour.
        """
        now = time.monotonic()
        self.known &= set(problems)
        busy = self.sending is not None and self.sending.is_alive()
        if busy or set(problems) <= self.known or (self.told is not None and now - self.told < QUIET):
            return
        log(problems)
        self.sending = threading.Thread(target=self.send, args=(problems,), daemon=True)
        self.sending.start()

    def send(self, problems):
        try:
            tell(self.settings.tell, self.settings.household, f"Guest mode is on, but not tight: {readable(problems)}")
        except Trouble as error:
            log([str(error)])
            return
        self.told, self.known = time.monotonic(), set(problems)

    def tick(self):
        """
        Returns:
            False when there is nothing left to keep.
        """
        with shared.alone(self.settings):
            if not guest.is_on(self.settings):
                return let_go(self.settings)
            problems = tighten(self.settings)
            due = self.due()
            if due:
                self.look(problems)
        if due:
            self.warn(problems)
        return True


def keep(settings, trouble, *, once):
    """
    Args:
        settings: the Settings.
        trouble: what is wrong with the config, for the household, or None.
        once: True to close everything and end, before any other service starts.

    Returns:
        One sentence.
    """
    if once:
        with shared.alone(settings):
            problems = tighten(settings) if guest.is_on(settings) else []
        if problems:
            log(problems)
        return "Closed what guest mode closes."
    keeper = Keeper(settings, trouble)
    while keeper.tick():
        time.sleep(TICK)
    return "Nothing is left to keep closed."
