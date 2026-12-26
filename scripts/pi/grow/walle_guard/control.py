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
        store.keep(off=store["off"] or time.time(), why="make grow-on did not get to its end")
        with released_unless_on(guard):
            if not guard.trial.go_home():
                raise ControlError("walle is not well with your main, so growing stays off. Run make diagnose-hermes")
            world.box.job("start")
            store.keep(off=0, why="")
    else:
        world.box.job("start")
    store.keep(news=target, report=None)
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
        ControlError: growing is off, but walle is not back at the owner's main yet, or not well with it, or the disk of the
            Pi does not take the note about it.
    """
    store = guard.store
    with store.patient():
        try:
            said = lead_home(guard)
        except ControlError as error:
            if store.refusal is None:
                raise
            raise ControlError(f"{error}. {words.unwritten(store.refusal)}") from error
    if store.refusal is not None:
        raise ControlError(f"{said} {words.unwritten(store.refusal)}") from store.refusal
    return said


def lead_home(guard):
    """Args:
        guard: the watcher.

    Returns:
        What to tell the owner.

    Raises:
        ControlError: growing is off, but walle is not back at the owner's main yet, or not well with it.
    """
    store = guard.store
    store.keep(off=store["off"] or time.time(), why="make grow-off did not get to its end")
    try:
        well = bring_home(guard)
    except (BoxError, GitError, Unanswered) as error:
        store.keep(why=reason_of(guard, error))
        raise ControlError(f"Growing is off, but walle is not back yet: {store['why']}. Run make grow-off again") from error
    store.keep(why="")
    try:
        guard.world.box.job("pause")
    except BoxError as error:
        store.keep(why="the job that opens his pull requests did not rest")
        raise ControlError(f"Growing is off and walle has only what you accepted, but {store['why']}. Run make grow-off again") from error
    if not well:
        raise ControlError(words.UNWELL_AT_HOME)
    said = "Growing is off, and it stays off. walle has only what you accepted."
    if not guard.trial.is_newest:
        said += words.OLD_MAIN
    return said


def bring_home(guard):
    """Args:
        guard: the watcher.

    Returns:
        Whether he is well with the owner's main.

    Raises:
        BoxError: the box does not do its part.
        GitError: the Pi cannot hand the owner's main over. His loader fetches it itself then.
        Unanswered: the same, because the Pi has to begin anew and does not reach GitHub.
            When he does not start again after it either, a note at the error says why.
    """
    box = guard.world.box
    try:
        well = come_home(guard)
    except (BoxError, GitError, Unanswered) as error:
        try:
            box.release()
            with guard.trial.announced():
                box.restart()
        except BoxError as second:
            error.add_note(str(second))
        raise
    box.release()
    return well


def come_home(guard):
    """Args:
        guard: the watcher.

    Returns:
        Whether he is well with the owner's main. A repository of the Pi that is torn begins anew for that.
    """
    try:
        return guard.trial.go_home()
    except GitError:
        places = guard.world.places
        guard.world.git.renew(places.address(places.owner), {f"refs/heads/{places.main}": OWNERS})
        return guard.trial.go_home()


def reason_of(guard, error):
    """Args:
        guard: the watcher.
        error: what kept walle from going back.

    Returns:
        The reason in plain words, and why he did not start again after it when he did not.
    """
    later = getattr(error, "__notes__", [])
    said = "; after that: ".join([str(error), *later])
    with contextlib.suppress(BoxError):
        if guard.world.box.is_deployed():
            return f"a deploy of his box runs, or one that was cut off left its sign, which ends by itself after six hours ({said})"
    if isinstance(error, BoxError):
        return f"his box did not do its part ({said}); look whether he is switched on"
    if later:
        return f"the Pi could not hand your main over, and walle did not start again to fetch it himself ({said})"
    return f"the Pi could not hand your main over ({said}), so walle started again and fetches it himself"


def show(guard):
    """Args:
        guard: the watcher.

    Returns:
        What is live, what waits and why.
    """
    return words.page(guard.store, guard.world.places)


