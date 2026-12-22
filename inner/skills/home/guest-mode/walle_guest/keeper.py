import sys
import threading
import time

from walle_common import Trouble, tell

from . import closing, devices, guest, shared

TICK = 1
LOOK = 20
QUIET = 900


def log(problems):
    print("; ".join(problems), file=sys.stderr, flush=True)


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
    # Exception: a button that was pressed meanwhile may have put its own name into the mute file, and that has to outlive a restart.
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
    def __init__(self, settings):
        self.settings = settings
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
            problems: what did not close; what else is open comes behind it.
        """
        settings = self.settings
        # Exception: what appeared in a memory folder since guest mode began is written down first, or off could not open it again.
        if settings.keep_file.exists() and any(map(closing.takes_memories, settings.memory_dirs)):
            guest.attempt(problems, guest.remember, settings)
            guest.attempt(problems, guest.close_memory, settings)
        if seen := guest.attempt(problems, guest.scan, settings):
            problems += guest.leaks(settings, *seen)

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
        # Exception: a chat can hang for a long time, and a new device must be closed all the same.
        self.sending = threading.Thread(target=self.send, args=(problems,), daemon=True)
        self.sending.start()

    def send(self, problems):
        try:
            tell(self.settings.tell, self.settings.household, f"Guest mode is on, but not tight: {'; '.join(problems)}.")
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


def keep(settings, *, once):
    """
    Args:
        settings: the Settings.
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
    keeper = Keeper(settings)
    while keeper.tick():
        time.sleep(TICK)
    return "Nothing is left to keep closed."
