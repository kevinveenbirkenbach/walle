import contextlib
import sys
import time
from dataclasses import dataclass, replace

from walle_grow.changes import changes, files
from walle_grow.git import WORK, GitError, Unanswered
from walle_grow.github import own_of
from walle_grow.judge import OWNER, numbers
from walle_grow.look import name_of, undone
from walle_grow.rules import RulesError
from walle_grow.state import OWNERS, Facts, Past, assemble, gather

from walle_guard import words
from walle_guard.box import INNER, BoxError, Busy, Deployed, Held
from walle_guard.plan import (
    Plan,
    brings,
    follow,
    in_turn,
    is_bad,
    lasts,
    merged_rows,
    moves,
    passing,
    pulls_of,
    smaller,
)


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
    def __init__(self, trial):
        """Args:
            trial: what brings a state into the box, with all it knows and talks to.
        """
        self.trial = trial
        self.world = trial.world
        self.store = trial.store
        self.settings = trial.settings

    def look(self):
        """Returns:
            Nothing. One look: build the live state, tell what waits, switch when it is time.
        """
        if self.store["off"] or not self.store["good"]:
            return
        self.store.keep(begun=time.time())
        try:
            notes = self.steps()
        except (BoxError, GitError, RulesError, Unanswered) as error:
            print(f"{type(error).__name__}: {error} {error.__cause__!r}", file=sys.stderr)
            notes = [words.trouble(error, time.time())]
        self.keep_notes([note for note in notes if note])
        self.send()
        self.store.keep(begun=0)

    def steps(self):
        """Returns:
            What the owner may want to know, one sentence each.
        """
        store, world = self.store, self.world
        if store["trial"] and store["trial"]["back"]:
            self.trial.finish()
        if not store["well"]:
            store.keep(well=self.trial.is_well(store["good"]))
        past, every = Past(dict(store["green"]), self.live(), tuple(store["grown"])), None
        try:
            every = world.github.pulls()
            facts = gather(world.git, world.github, world.places, past, every)
        except (GitError, RulesError, Unanswered):
            self.drop("")
            if every is not None:
                self.let_go(every)
            raise
        finally:
            store.keep(green=past.green)
        plan = self.plan(facts)
        self.tell_waiting(plan)
        self.drop(plan.next.commit)
        return [plan.note, self.next_step(facts, plan), words.unread(facts.unread), world.program.aged(facts.main)]

    def let_go(self, every):
        """Args:
            every: every pull request the owner's repository ever had.

        Returns:
            Nothing. Nobody can tell what may come, but the list of GitHub still tells what the owner closed, and their
            main what they took back. That leaves him, the closed ones first, the rest at the next look. Nothing else
            moves him away from the main he is well with.
        """
        world, places, live = self.world, self.world.places, self.live()
        own = own_of(every, places)
        main, named = self.newest_main()
        follow(world.git, self.store, main)
        gone = frozenset(pull.number for pull, _ in undone(world.git, files(world.git, main), own))
        there = {pull.number for pull in own if pull.state != "closed"} - gone
        stays = tuple((replace(pull, head=live[pull.number]), (), []) for pull in own if pull.number in live.keys() & there)
        facts = Facts(named, own, (), stays, (), gone, {})
        leaves = not live.keys() <= there
        stays_put = leaves or main == self.store["suspect"]["main"] or not self.takes_back(main)
        small = smaller(world.git, self.store["main"] if stays_put else main, facts, there)
        self.next_step(facts, Plan(small, small, small, (), leaves, ""))

    def newest_main(self):
        """Returns:
            The newest commit of the owner's main that is here, and the one GitHub names. Both differ as long as GitHub
            names it but does not send it.
        """
        git, places = self.world.git, self.world.places
        address, name = places.address(places.owner), f"refs/heads/{places.main}"
        try:
            git.fetch(address, {name: OWNERS})
        except (GitError, Unanswered):
            with contextlib.suppress(Unanswered):
                return git.text("rev-parse", OWNERS), git.heads(address, name).get(name)
        here = git.text("rev-parse", OWNERS)
        return here, here

    def takes_back(self, main):
        """Args:
            main: a commit of the owner's main.

        Returns:
            Whether something he has from the last good one is gone there, or is again as it was before.
        """
        git, good = self.world.git, self.store["main"]
        found = [each for each in changes(git, good, main, WORK) if each.path.startswith(f"{INNER}/")]
        return any(each.new is None or self.was_there(good, each) for each in found)

    def was_there(self, main, change):
        """Args:
            main: a commit of the owner's main.
            change: a file that changes after it.

        Returns:
            Whether the file already held on that main, or before it, what it becomes.
        """
        words = ("log", "-1", "-m", "--first-parent", "--format=%H", f"--find-object={change.new.blob}", main)
        return self.world.git.text(*words, "--", f":(literal){change.path}") != ""

    def live(self):
        """Returns:
            The commit he has of each pull request, by its number.
        """
        return {number: commit for number, commit, _ in self.store["live"]}

    def drop(self, wanted):
        """Args:
            wanted: the live state the box should take now, or "" when nobody knows it.

        Returns:
            Nothing. A switch to another one that was cut off no longer counts, and he goes back. One that only took away
            is no way ahead, so it goes on when nobody knows better, and a better one takes its place. One that gives him
            the same is no better: he may be ill with it already, and only the end of the switch brings him back.

        Raises:
            Busy: he may still work with it, but somebody waits for an answer. Whoever starts him meanwhile, he comes up
                with the last good one, unless a git that hangs kept the box from taking it.
        """
        trial, world = self.store["trial"], self.world
        if not trial or trial["commit"] == wanted:
            return
        if trial["smaller"] and wanted:
            if moves(world.git, trial["commit"], wanted):
                self.store.keep(trial=None, switched=trial["rested"])
            return
        if not trial["smaller"]:
            with contextlib.suppress(Held):
                world.box.take(world.git, trial["home"], world.places.address(world.places.owner))
            trial = trial | {"back": True}
        if self.is_busy():
            raise Busy("a switch that was cut off waits until he is not busy")
        self.store.keep(trial=trial)
        self.trial.finish()

    def keep_notes(self, notes):
        """Args:
            notes: what the owner may want to know, one sentence each.
        """
        if self.store["report"] is not None:
            self.store.keep(report=self.store["report"] | {"notes": notes})
        elif notes:
            self.store.keep(report={"at": time.time(), "joined": self.store["live"], "waiting": [], "notes": notes})

    def tell_waiting(self, plan):
        """Args:
            plan: what this look found.
        """
        rows = [words.row_of([pull.number, pull.head, pull.title], reasons) for pull, reasons in plan.waiting]
        known = {row["number"] for row in rows if row["who"] == OWNER}.intersection(self.store["told"])
        fresh = [row for row in rows if row["who"] == OWNER and row["number"] not in known]
        news = [words.waiting_message(self.world.places, fresh)] if fresh else []
        self.store.keep(
            told=sorted(known | {row["number"] for row in fresh}),
            outbox=[*self.store["outbox"], *news],
            report={"at": time.time(), "joined": pulls_of(plan.whole), "waiting": rows, "notes": []},
        )

    def plan(self, facts):
        """Args:
            facts: everything the live state depends on.

        Returns:
            What he should have. What has to leave him leaves alone and first, so that nothing new and no new main can
            hold it back; the same small state is right while the newest main makes him ill.
        """
        git = self.world.git
        public = assemble(git, facts, {})
        note = self.compare(public.commit)
        follow(git, self.store, facts.main)
        looked, newer, whole = in_turn(git, self.store, facts, note or ("" if self.store["well"] else words.LATER))
        makes_ill = is_bad(self.store, facts.main)
        fine, kept = passing(self.store["waits"], facts, looked)
        leaves = not self.live().keys() <= (kept if makes_ill else fine) and not self.has_same(INNER, whole.commit)
        small = smaller(git, self.store["main"], facts, kept) if leaves or makes_ill else whole
        return Plan(public, whole, small, merged_rows([*whole.waiting, *newer]), leaves, words.BAD_MAIN if makes_ill else note)

    def next_step(self, facts, plan):
        """Args:
            facts: everything the live state depends on.
            plan: what he should have.

        Returns:
            Why the box does not take it now, or "".
        """
        has_begun = self.store["trial"] is not None
        if not has_begun and self.has_same(INNER, plan.next.commit):
            return self.confirm(plan.next)
        hurdle = self.hurdle(facts, plan)
        if hurdle:
            return hurdle
        if not has_begun:
            self.trial.begin(plan.next, plan.leaves)
        self.trial.finish()
        return ""

    def compare(self, public):
        """Args:
            public: the live state everybody can work out.

        Returns:
            What the owner may want to know when the branch of the fork holds another one, or "". The box asks for every
            check each time, so when both begin to differ, nothing counts as green here any more until it is asked again.
        """
        if self.shown() == public:
            self.store.keep(differs=0)
            return ""
        if self.store["differs"]:
            with contextlib.suppress(BoxError):
                self.world.box.job("start")
        else:
            self.store.keep(differs=time.time(), green={})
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
        if state.commit != self.store["good"] and not self.trial.is_well(state.commit):
            return "He is not well right now. The next look decides."
        self.trial.settle(state.commit, state.main, pulls_of(state))
        return ""

    def shown(self):
        """Returns:
            The commit the fork shows as its live state, or None, also when the fork does not answer.
        """
        places = self.world.places
        name = f"refs/heads/{places.live}"
        try:
            return self.world.git.heads(places.address(places.fork), name).get(name)
        except Unanswered:
            return None

    def hurdle(self, facts, plan):
        """Args:
            facts: everything the live state depends on.
            plan: what he should have; its next step is new for the box.

        Returns:
            What stands in the way right now, or "". GitHub is asked again at the very end.
        """
        switched, rest = self.store["switched"], self.settings["rest_seconds"]
        if not self.store["trial"] and lasts(switched, rest):
            return f"Something new is ready. He takes it after {words.clock(switched + rest)}, so that he does not restart all day."
        if self.is_elsewhere():
            return f"{words.SOURCE}."
        if self.is_busy():
            return "Something new is ready. He takes it as soon as he is not busy."
        if self.has_moved(facts, plan):
            return "Something changed on GitHub a moment ago. The next look decides."
        return ""

    def is_elsewhere(self):
        """Returns:
            Whether the loader of Hermes says that it reads something else than the owner's main.
        """
        world = self.world
        try:
            return world.box.source() != [world.places.address(world.places.owner), world.places.main]
        except BoxError:
            return False

    def is_busy(self):
        """Returns:
            Whether a restart would disturb him now. Hermes can keep the mark of an answer that is over, so after a while
            without a pause it does not count any more.

        Raises:
            Deployed: a deploy runs.
        """
        if self.is_deployed():
            raise Deployed("a deploy of the box runs")
        self.store.keep(ready=self.store["ready"] or time.time())
        waits = lasts(self.store["ready"], self.settings["patience_seconds"])
        return not self.is_quiet() and waits

    def is_deployed(self):
        """Returns:
            Whether the box says that a deploy runs. When it does not say it, he only counts as busy.
        """
        try:
            return self.world.box.is_deployed()
        except BoxError:
            return False

    def is_quiet(self):
        """Returns:
            Whether two looks with a pause between find neither a question he answers nor a deploy.
        """
        for pause in (self.settings["quiet_seconds"], 0):
            if not self.is_free():
                return False
            time.sleep(pause)
        return True

    def is_free(self):
        """Returns:
            Whether no deploy runs and nobody waits for his answer. Nobody does while he is ill. When he does not say it,
            he counts as busy.
        """
        box = self.world.box
        try:
            return not box.is_deployed() and (not box.is_healthy() or box.is_quiet())
        except BoxError:
            return False

    def has_moved(self, facts, plan):
        """Args:
            facts: everything the live state depends on, as gathered before.
            plan: what he should have.

        Returns:
            Whether GitHub says something else by now. What brings nothing new waits only for the owner, never for walle
            or for an answer, so that nobody can hold back a no.

        Raises:
            Unanswered: GitHub does not say it, and something new would come.
        """
        world, places, live = self.world, self.world.places, self.live()
        name, is_new = f"refs/heads/{places.main}", brings(plan.next, self.store["live"])
        try:
            main = world.git.heads(places.address(places.owner), name).get(name)
            own = own_of(world.github.pulls(), places)
        except Unanswered:
            if is_new or plan.next.main != self.store["main"]:
                raise
            return False
        if is_new:
            is_same = (main, own, self.shown()) == (facts.main, facts.own, plan.public.commit)
            return not is_same or self.has_turned(plan.next)
        states = [[(pull.number, pull.state) for pull in each if pull.number in live] for each in (own, facts.own)]
        return main != facts.main or states[0] != states[1]

    def has_turned(self, state):
        """Args:
            state: a live state with something new.

        Returns:
            Whether the checks of something new in it ran again or are no longer green. That is asked anew at the next
            look.

        Raises:
            Unanswered: GitHub does not say it.
        """
        there, green = [pull[:2] for pull in self.store["live"]], self.store["green"]
        new = {name_of(pull.number, pull.head): pull for pull in state.joined if [pull.number, pull.head] not in there}
        turned = [name for name, pull in new.items() if numbers(self.world.github.runs(pull)) != green[name]["runs"]]
        self.store.keep(green={name: found for name, found in green.items() if name not in turned})
        return bool(turned)

    def has_same(self, place, commit):
        """Args:
            place: a folder.
            commit: a commit the Pi holds.

        Returns:
            Whether Hermes says that he already works with exactly what the commit holds there.
        """
        git = self.world.git
        try:
            loaded = git.named(f"{self.world.box.loaded()}:{place}")
        except BoxError:
            return False
        return loaded != "" and loaded == git.named(f"{commit}:{place}")

    def send(self):
        """Returns:
            Nothing. Each message leaves once; what does not get through waits for the next look.
        """
        for message in self.store["outbox"]:
            with contextlib.suppress(BoxError):
                self.world.box.say(self.store["news"], words.short(message))
                self.store.keep(outbox=[each for each in self.store["outbox"] if each is not message])
