import contextlib
import sys
import time
from dataclasses import dataclass

from walle_grow.git import GitError, Unanswered
from walle_grow.judge import GITHUB, OWNER, Reason
from walle_grow.pages import SKILL
from walle_grow.rules import RulesError
from walle_grow.state import OWNERS, assemble, gather

from walle_guard import words
from walle_guard.box import INNER, OWN, BoxError, Deployed, expected
from walle_guard.pulls import brings, has_failed, ill, pulls_of, with_new

GOOD, TRIAL = "refs/walle/good", "refs/walle/trial"


@dataclass(frozen=True)
class World:
    """Args:
        git: repository of the Pi.
        github: the public pages, read without a key.
        places: where everything lies.
        box: walle's box.
        program: this program as it is installed.
    """

    git: object
    github: object
    places: object
    box: object
    program: object


class Guard:
    def __init__(self, world, store, settings):
        """Args:
            world: everything this program talks to.
            store: its memory.
            settings: its settings.
        """
        self.world = world
        self.store = store
        self.settings = settings

    def look(self):
        """Returns:
            Nothing. One look: finish what was cut off, build the live state, tell what waits, switch when it is time.
        """
        if self.store["off"] or not self.store["good"]:
            return
        notes = []
        try:
            if self.store["trial"]:
                self.go_on()
            if not self.store["well"]:
                self.store.keep(well=self.is_well(self.store["good"]))
            facts = gather(self.world.git, self.world.github, self.world.places)
            public = assemble(self.world.git, facts, {})
            state = assemble(self.world.git, facts, ill(self.store["failed"], public))
            self.tell_waiting(state)
            notes = [self.next_step(facts, public, state), self.world.program.aged(state.main)]
        except (BoxError, GitError, RulesError, Unanswered) as error:
            print(f"{type(error).__name__}: {error} {error.__cause__!r}", file=sys.stderr)
            notes = [words.trouble(error, time.time())]
        self.keep_notes([note for note in notes if note])
        self.send()

    def keep_notes(self, notes):
        """Args:
            notes: what the owner may want to know, one sentence each.
        """
        if self.store["report"] is not None:
            self.store.keep(report=self.store["report"] | {"notes": notes})
        elif notes:
            self.store.keep(report={"at": time.time(), "joined": self.store["live"], "waiting": [], "notes": notes})

    def tell_waiting(self, state):
        """Args:
            state: the live state as built just now.
        """
        rows = [words.row_of(pull, reasons) for pull, reasons in state.waiting]
        there = {pull.number for pull in state.joined} | {row["number"] for row in rows}
        known = there.intersection(self.store["told"])
        fresh = [row for row in rows if row["who"] == OWNER and row["number"] not in known]
        news = [words.waiting_message(self.world.places, fresh)] if fresh else []
        self.store.keep(
            told=sorted(known | {row["number"] for row in fresh}),
            outbox=[*self.store["outbox"], *news],
            report={"at": time.time(), "joined": pulls_of(state), "waiting": rows, "notes": []},
        )

    def next_step(self, facts, public, state):
        """Args:
            facts: everything the live state depends on.
            public: the live state everybody can work out, which the branch of the fork has to hold.
            state: the same without what made him ill.

        Returns:
            Why the box does not take it now, or "".
        """
        note = self.compare(public.commit)
        if note:
            new = {tuple(pull[:2]): [Reason(GITHUB, note)] for pull in brings(state, self.store["live"])}
            state = assemble(self.world.git, facts, ill(self.store["failed"], public) | new)
        if has_failed(self.store["failed"], state):
            return "He fell ill with what you merged or closed last, so he stays with the version before it."
        if self.has_same(INNER, state.commit):
            return self.confirm(state) or note
        return self.obstacle(public.commit, state) or self.switch(state) or note

    def compare(self, public):
        """Args:
            public: the live state everybody can work out.

        Returns:
            What the owner may want to know when the branch of the fork holds another one, or "".
        """
        if self.shown() == public:
            self.store.keep(differs=0)
            return ""
        if self.store["differs"]:
            self.world.box.job("start")
        self.store.keep(differs=self.store["differs"] or time.time())
        return words.differs(self.store["differs"])

    def confirm(self, state):
        """Args:
            state: a live state with the rules and skills Hermes says he works with.

        Returns:
            Why it does not count as good yet, or "".
        """
        world = self.world
        if world.box.holds() != state.commit:
            world.box.take(world.git, state.commit, world.places.address(world.places.owner))
        if state.commit != self.store["good"] and not self.is_well(state.commit):
            return "He is not well right now. The next look decides."
        self.settle(state.commit, state.main, pulls_of(state))
        return ""

    def shown(self):
        """Returns:
            The commit the fork shows as its live state, or None.
        """
        places = self.world.places
        name = f"refs/heads/{places.live}"
        return self.world.git.heads(places.address(places.fork), name).get(name)

    def obstacle(self, public, state):
        """Args:
            public: the live state everybody can work out.
            state: a live state that is new for the box.

        Returns:
            What stands in the way right now, or "".
        """
        world = self.world
        ready = self.store["switched"] + self.settings["rest_seconds"]
        if time.time() < ready:
            return f"Something new is ready. He takes it after {words.clock(ready)}, so that he does not restart all day."
        if world.box.source() != [world.places.address(world.places.owner), world.places.main]:
            return f"{words.SOURCE}."
        if self.is_busy():
            return "Something new is ready. He takes it as soon as he is not busy."
        if (brings(state, self.store["live"]) and self.shown() != public) or self.has_moved(state):
            return "Something changed on GitHub a moment ago. The next look decides."
        return ""

    def is_busy(self):
        """Returns:
            Whether a restart would disturb him now. Hermes can keep the mark of an answer that is over, so after a while
            without a pause only a deploy still counts.
        """
        if self.world.box.is_deployed():
            return True
        self.store.keep(ready=self.store["ready"] or time.time())
        waits = time.time() < self.store["ready"] + self.settings["patience_seconds"]
        return not self.is_quiet() and waits

    def is_quiet(self):
        """Returns:
            Whether two looks with a pause between find neither a question he answers nor a deploy.
        """
        box = self.world.box
        for pause in (self.settings["quiet_seconds"], 0):
            if box.is_deployed() or not box.is_quiet():
                return False
            time.sleep(pause)
        return True

    def has_moved(self, state):
        """Args:
            state: the live state as built before.

        Returns:
            Whether one of its facts is another one by now.
        """
        world, places = self.world, self.world.places
        main = f"refs/heads/{places.main}"
        return world.git.heads(places.address(places.owner), main).get(main) != state.main or not (
            set(state.joined) <= set(world.github.pulls(places.fork, "open"))
        )

    def has_same(self, place, commit):
        """Args:
            place: a folder.
            commit: a commit the Pi holds.

        Returns:
            Whether Hermes already works with exactly what the commit holds there.
        """
        git, loaded = self.world.git, self.world.box.loaded()
        if not git.holds("cat-file", "-e", f"{loaded}:{place}"):
            return False
        return git.text("rev-parse", f"{loaded}:{place}") == git.text("rev-parse", f"{commit}:{place}")

    def settle(self, commit, main, pulls):
        """Args:
            commit: a live state he is well with.
            main: newest commit of the owner's main in it.
            pulls: the pull requests in it.
        """
        self.world.git.raw("update-ref", GOOD, commit)
        self.store.keep(good=commit, main=main, live=pulls, ready=0)

    def switch(self, state):
        """Args:
            state: the live state the box takes now.

        Returns:
            "", because he either lives with it or is back.
        """
        pulls = pulls_of(state)
        trial = {
            "commit": state.commit,
            "main": state.main,
            "main_is_new": state.main != self.store["main"],
            "pulls": pulls,
            "fresh": brings(state, self.store["live"]),
            "back": False,
        }
        self.world.git.raw("update-ref", TRIAL, state.commit)
        self.store.keep(trial=trial, ready=0)
        self.finish_trial()
        return ""

    def go_on(self):
        """Raises:
            BoxError: he is well and busy, so the trial that was cut off waits; nobody's answer is cut off for it.
        """
        box = self.world.box
        if not self.store["trial"]["back"] and box.is_healthy() and self.is_busy():
            raise BoxError("the trial waits until he is not busy")
        self.store.keep(ready=0)
        self.finish_trial()

    def finish_trial(self):
        """Raises:
            BoxError: the box is out of reach or a deploy came between; the next look goes on from here.
        """
        self.refuse_deploy(("", OWN))
        with self.announced():
            trial = self.store["trial"]
            if not trial["back"]:
                if self.starts_well(trial["commit"]):
                    self.pass_trial(trial)
                    return
                self.refuse_deploy((OWN,))
                self.store.keep(trial=trial | {"back": True})
            self.fail_trial(trial, self.starts_well(self.store["good"]))

    def refuse_deploy(self, allowed):
        """Args:
            allowed: signs that may stand in the box now.

        Raises:
            Deployed: a deploy runs, or came between, so nobody can say what makes him ill.
        """
        if self.world.box.sign() not in allowed:
            raise Deployed("a deploy of the box runs or came between")

    @contextlib.contextmanager
    def announced(self):
        """Yields:
            Nothing; meanwhile the watcher of the containers sees the sign and lets the restart pass.
        """
        self.world.box.raise_sign()
        try:
            yield
        finally:
            with contextlib.suppress(BoxError):
                self.world.box.lower_sign()

    def pass_trial(self, trial):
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
            grown=[*grown, *(pull for pull in there if pull not in grown)],
            outbox=[*self.store["outbox"], *news],
        )

    def fail_trial(self, trial, well):
        """Args:
            trial: what he was not well with.
            well: whether he is well again with the last good commit.
        """
        fresh = [(number, title) for number, _, title in trial["fresh"]]
        entry = {
            "commit": trial["commit"],
            "fresh": trial["fresh"],
            "main": trial["main"] if trial["main_is_new"] else "",
        }
        self.store.keep(
            trial=None,
            well=well,
            failed=with_new(self.store["failed"], entry),
            outbox=[*self.store["outbox"], words.back_message(self.world.places, fresh, trial["main_is_new"], well)],
        )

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
        """
        world, places = self.world, self.world.places
        with contextlib.suppress(Unanswered):
            world.git.fetch(places.address(places.owner), {f"refs/heads/{places.main}": OWNERS})
        main = world.git.text("rev-parse", "--verify", OWNERS)
        with self.announced():
            well = self.starts_well(main)
        self.settle(main, main, [])
        failed = [entry for entry in self.store["failed"] if entry["fresh"]]
        self.store.keep(trial=None, failed=failed, well=well, switched=0)
        return well

    def send(self):
        """Returns:
            Nothing. Each message leaves once; what does not get through waits for the next look.
        """
        for message in self.store["outbox"]:
            with contextlib.suppress(BoxError):
                self.world.box.say(self.store["news"], words.short(message))
                self.store.keep(outbox=[each for each in self.store["outbox"] if each is not message])
