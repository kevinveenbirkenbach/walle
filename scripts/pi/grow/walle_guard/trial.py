import contextlib
import time

from walle_grow.git import MOST_BYTES, GitError, Limit, Unanswered
from walle_grow.pages import SKILL
from walle_grow.state import OWNERS

from walle_guard import words
from walle_guard.box import OWN, BoxError, Deployed, expected
from walle_guard.plan import brings, pulls_of, to_blame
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
            "main_is_new": state.main != self.store["main"],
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
        with self.announced():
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
        grown = self.store["grown"]
        fresh = [(number, title) for number, head, title in trial["fresh"] if [number, head] not in grown]
        news = [words.live_message(self.world.places, fresh)] if fresh else []
        self.settle(trial["commit"], trial["main"], trial["pulls"])
        there = [pull[:2] for pull in trial["pulls"]]
        self.store.keep(
            trial=None,
            well=True,
            single=[pull for pull in self.store["single"] if pull not in there],
            grown=[*grown, *(pull for pull in there if pull not in grown)],
            outbox=[*self.store["outbox"], *news],
        )

    def failed(self, trial, well):
        """Args:
            trial: what he was not well with, or a switch that no longer counts.
            well: whether he is well again without it. Only then it is to blame.
        """
        if trial["home"] != self.store["good"]:
            self.settle(trial["home"], self.store["main"], [])
        news, changes = [], {} if trial["ill"] else {"switched": trial["rested"]}
        if well and trial["ill"] and (trial["pulls"] or trial["main_is_new"]):
            news, changes = self.news(trial), to_blame(self.store, trial)
        elif self.store["well"] and not well:
            news = [words.UNWELL]
        self.store.keep(trial=None, well=well, outbox=[*self.store["outbox"], *news], **changes)

    def news(self, trial):
        """Args:
            trial: what he was not well with; he is well again without it.

        Returns:
            What to tell the owner. A main of theirs that made him ill alone is told once, however often it is tried.
        """
        before = self.store["suspect"]
        is_told = not trial["pulls"] and before["main"] == trial["main"] and before["at"]
        return [] if is_told else [words.back_message(self.world.places, trial)]

    def starts_well(self, commit):
        """Args:
            commit: what Hermes loads at the start that happens now.

        Returns:
            Whether he gets well with it in time.

        Raises:
            BoxError: the box did not take the commit, so nothing was started.
        """
        box = self.world.box
        box.take(self.world.git, commit, self.world.places.address(self.world.places.owner))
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
        self.settle(main, main, [])
        self.store.keep(trial=None, single=[], suspect=NOBODY, well=well, switched=0, waits={}, report=None, begun=0)
        return well
