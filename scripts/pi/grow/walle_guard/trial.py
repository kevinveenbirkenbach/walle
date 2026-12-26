import contextlib
import time

from walle_grow.git import MOST_BYTES, GitError, Limit, Unanswered
from walle_grow.pages import SKILL
from walle_grow.state import OWNERS

from walle_guard import words
from walle_guard.box import OWN, BoxError, Deployed, Held, expected
from walle_guard.plan import brings, left_out, moves, pulls_of, to_blame, without
from walle_guard.store import NOBODY

GOOD, TRIAL = "refs/walle/good", "refs/walle/trial"
SOON = Limit(30, MOST_BYTES)


class Trial:
    def __init__(self, world, store, settings):
        """Args:
            world: everything this program talks to.
            store: its memory.
            settings: its settings.
        """
        self.world = world
        self.store = store
        self.settings = settings
        self.is_signed = False
        self.is_newest = True

    def begin(self, state, is_smaller):
        """Args:
            state: the live state the box takes now.
            is_smaller: whether it only takes away. Then the way back leads to the owner's main alone, because what he
                has holds something that has to leave.
        """
        trial = {
            "commit": state.commit,
            "main": state.main,
            "main_is_new": moves(self.world.git, self.store["main"], state.main),
            "pulls": pulls_of(state),
            "fresh": brings(state, self.store["live"]),
            "home": self.store["main"] if is_smaller else self.store["good"],
            "smaller": is_smaller,
            "rested": self.store["switched"],
            "back": False,
            "ill": False,
        }
        self.world.git.raw("update-ref", TRIAL, state.commit)  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
        self.store.keep(trial=trial, ready=0)

    def finish(self):
        """Raises:
            BoxError: the box is out of reach or a deploy came between; the next look goes on from here.
        """
        with self.announced(), self.store.patient():
            self.refuse_deploy()
            trial = self.store["trial"]
            if not trial["back"]:
                if self.starts_well(trial["commit"]):
                    self.passed(trial)
                    return
                self.refuse_deploy()
                trial = trial | {"back": True, "ill": True}
                self.store.keep(trial=trial)
            self.failed(trial, self.starts_well(trial["home"]))

    def refuse_deploy(self):
        """Raises:
            Deployed: a deploy runs, or came between, so nobody can say what makes him ill. When the box could not put up
                our sign and does not say whose stands there, nothing speaks for a deploy.
        """
        try:
            sign = self.world.box.sign()
        except BoxError:
            sign = ""
        if sign != OWN and (sign or self.is_signed):
            raise Deployed("a deploy of the box runs or came between")

    @contextlib.contextmanager
    def announced(self):
        """Yields:
            Nothing; meanwhile the watcher of the containers sees the sign and lets the restart pass. The sign of a
            deploy does the same, so none comes beside it.
        """
        with contextlib.suppress(BoxError):
            self.world.box.raise_sign()
            self.is_signed = True
        try:
            yield
        finally:
            with contextlib.suppress(BoxError):
                self.world.box.lower_sign()

    def settle(self, commit, main, pulls):
        """Args:
            commit: a live state he is well with, or the owner's main alone.
            main: newest commit of the owner's main in it.
            pulls: the pull requests in it.
        """
        suspect = self.store["suspect"] if main == self.store["main"] else NOBODY
        self.world.git.raw("update-ref", GOOD, commit)  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
        self.store.keep(good=commit, main=main, live=pulls, ready=0, suspect=suspect)

    def passed(self, trial):
        """Args:
            trial: what he is well with.
        """
        store, there = self.store, [pull[:2] for pull in trial["pulls"]]
        fresh = [(number, title) for number, head, title in trial["fresh"] if [number, head] not in store["grown"]]
        news = [words.live_message(self.world.places, fresh)] if fresh else []
        tried = [] if trial["smaller"] else store["once"]
        self.settle(trial["commit"], trial["main"], trial["pulls"])
        store.keep(
            trial=None,
            well=True,
            single=without(store["single"], there),
            once=without(store["once"], tried),
            later=without([*store["later"], *tried], there),
            grown=[*store["grown"], *without(there, store["grown"])],
            outbox=[*store["outbox"], *news],
        )

    def failed(self, trial, well):
        """Args:
            trial: what he was not well with, or a switch that no longer counts.
            well: whether he is well again without it. Only then it is to blame.
        """
        store = self.store
        if trial["home"] != store["good"]:
            self.settle(trial["home"], store["main"], [])
        if well and trial["ill"]:
            store.keep(trial=None, well=True, outbox=[*store["outbox"], *self.news(trial)], **to_blame(store, trial))
            store.keep(report=left_out(store, trial))
            return
        news = [words.UNWELL] if store["well"] and not well else []
        switched = store["switched"] if trial["ill"] else trial["rested"]
        store.keep(trial=None, well=well, outbox=[*store["outbox"], *news], switched=switched)

    def news(self, trial):
        """Args:
            trial: what he was not well with; he is well again without it.

        Returns:
            What to tell the owner, nothing when only something left him or when they know it.
        """
        store = self.store
        if self.is_told(trial) or not (trial["pulls"] or trial["main_is_new"]):
            return []
        waiting = store["report"]["waiting"] if store["report"] else []
        hoped = [row for row in waiting if [row["number"], row.get("commit")] in store["once"]]
        return [words.back_message(self.world.places, trial, store["more"], hoped)]

    def is_told(self, trial):
        """Args:
            trial: what he was not well with; he is well again without it.

        Returns:
            Whether the owner knows it. A main of theirs that made him ill alone is told once, however often it is tried.
            Several that made him ill together are told once, however often a part of them does it again. One that made him
            ill alone is told once more only when nothing else is left that it may need.
        """
        store, fresh, before = self.store, [pull[:2] for pull in trial["fresh"]], self.store["suspect"]
        if not trial["pulls"]:
            return before["main"] == trial["main"] and before["at"] != 0
        told = [*store["single"], *store["later"]] if len(fresh) > 1 else store["later"] if store["more"] else []
        return fresh != [] and not without(fresh, told)

    def starts_well(self, commit):
        """Args:
            commit: what Hermes loads at the start that happens now.

        Returns:
            Whether he gets well with it in time.

        Raises:
            BoxError: the box did not take the commit, so nothing was started.
        """
        box = self.world.box
        self.hand_over(commit)
        self.store.keep(switched=time.time())
        with contextlib.suppress(BoxError):
            box.restart()
        end = time.monotonic() + self.settings["well_seconds"]
        while time.monotonic() < end:
            if self.is_well(commit):
                time.sleep(self.settings["look_seconds"])
                if self.is_well(commit):
                    return True
            time.sleep(self.settings["look_seconds"])
        return False

    def hand_over(self, commit):
        """Args:
            commit: what Hermes loads at the start that comes right after this.

        Raises:
            BoxError: the box did not take it. A git of his loader that hangs ends with him, so he starts once more before
                that is certain.
        """
        world = self.world
        address = world.places.address(world.places.owner)
        try:
            world.box.take(world.git, commit, address)
        except Held:
            world.box.restart()
            world.box.take(world.git, commit, address)

    def is_well(self, commit):
        """Args:
            commit: what Hermes should have loaded.

        Returns:
            Whether he is healthy and every rule and skill he has is the checked one, with no skill beside them.
        """
        box = self.world.box
        try:
            if not box.is_healthy():
                return False
            there, wanted = box.rules(), expected(self.world.git, commit)
        except BoxError:
            return False
        extra = [path for path in there if path.rpartition("/")[2] == SKILL and path not in wanted]
        return not extra and all(there.get(path) == blob for path, blob in wanted.items())

    def go_home(self):
        """Returns:
            Whether he is well with the owner's main alone, the newest one the Pi can get. No rest follows.

        Raises:
            BoxError: he did not start with it, so he still has what he had before.
        """
        world, places = self.world, self.world.places
        self.is_newest = False
        with contextlib.suppress(GitError, Unanswered):
            world.git.fetch_within(SOON, places.address(places.owner), {f"refs/heads/{places.main}": OWNERS})
            self.is_newest = True
        main = world.git.text("rev-parse", "--verify", OWNERS)
        with self.announced():
            well = self.starts_well(main)
        if not well and world.box.loaded() != main:
            raise BoxError("he did not start with your main")
        with contextlib.suppress(GitError):
            world.git.raw("update-ref", GOOD, main)  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
        self.store.keep(good=main, main=main, live=[], trial=None, single=[], suspect=NOBODY)
        self.store.keep(well=well, ready=0, switched=0, waits={}, report=None, begun=0)
        return well
