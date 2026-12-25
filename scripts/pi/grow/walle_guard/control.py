import contextlib
import time

from walle_grow.git import GitError, Unanswered
from walle_grow.rules import rules_of
from walle_grow.state import OWNERS

from walle_guard import words
from walle_guard.box import BoxError
from walle_guard.program import HOMES

MESSENGERS = ("matrix", "telegram")


class ControlError(Exception):
    pass


def turn_on(guard, news):
    """Args:
        guard: the watcher.
        news: messenger that brings the messages, or "" to keep the one from before.

    Returns:
        What to tell the owner.

    Raises:
        ControlError: something is missing that only the owner can give.
    """
    world, store = guard.world, guard.store
    target = news or store["news"]
    if target not in MESSENGERS:
        raise ControlError(f"Say where the messages go: make grow-on NEWS={' or NEWS='.join(MESSENGERS)}")
    wanted = [world.places.address(world.places.owner), world.places.main]
    if world.box.source() != wanted:
        raise ControlError(words.SOURCE)
    bring = world.git.renew if store["off"] else world.git.fetch
    bring(wanted[0], {f"refs/heads/{world.places.main}": OWNERS})
    rules_of(world.git, OWNERS)
    if store["off"] or not store["good"] or not guard.has_same(HOMES["walle_grow"], OWNERS):
        store.keep(off=store["off"] or time.time(), undone=True)
        with released_unless_on(guard):
            if not guard.go_home():
                raise ControlError("walle is not well with your main, so growing stays off. Run make diagnose-hermes")
            world.box.job("start")
            store.keep(off=0, undone=False)
    else:
        world.box.job("start")
    store.keep(news=target)
    return "Growing is on. What keeps your rules comes by itself, the rest waits for you."


@contextlib.contextmanager
def released_unless_on(guard):
    """Args:
        guard: the watcher.

    Yields:
        Nothing. When growing does not get on, his loader asks GitHub again, so that he follows the owner's main as before.
    """
    try:
        yield
    finally:
        if guard.store["off"]:
            with contextlib.suppress(BoxError):
                guard.world.box.release()


def turn_off(guard):
    """Args:
        guard: the watcher.

    Returns:
        What to tell the owner.

    Raises:
        ControlError: growing is off, but walle is not back at the owner's main yet, or not well with it.
    """
    guard.store.keep(off=guard.store["off"] or time.time(), undone=True)
    try:
        try:
            well = come_home(guard)
        finally:
            guard.world.box.release()
        if well:
            rest(guard)
    except (BoxError, GitError, Unanswered) as error:
        raise ControlError(f"Growing is off, but walle is not back yet: {error}. Run make grow-off again") from error
    if not well:
        with contextlib.suppress(BoxError):
            rest(guard)
        raise ControlError(
            "Growing is off and walle has your main, but he is not well with it. If you merged something just now, undo "
            "that on GitHub and run make grow-off again. Else run make diagnose-hermes, and make grow-off when he is well"
        )
    return "Growing is off, and it stays off. walle has only what you accepted."


def come_home(guard):
    """Args:
        guard: the watcher.

    Returns:
        Whether he is well with the owner's main. A repository of the Pi that is torn begins anew for that.
    """
    try:
        return guard.go_home()
    except GitError:
        places = guard.world.places
        guard.world.git.renew(places.address(places.owner), {f"refs/heads/{places.main}": OWNERS})
        return guard.go_home()


def rest(guard):
    """Args:
        guard: the watcher.

    Returns:
        Nothing. The job that opens the pull requests rests, and with that nothing is left to do.
    """
    guard.world.box.job("pause")
    guard.store.keep(undone=False)


def show(guard):
    """Args:
        guard: the watcher.

    Returns:
        What is live, what waits and why.
    """
    return words.page(guard.store, guard.world.places)


