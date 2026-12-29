from dataclasses import dataclass

from walle_reader import answer, change, question, table
from walle_reader.store import Kept
from walle_reader.table import Waits

GO, WAIT, REPAIR = "go", "wait", "repair"


@dataclass(frozen=True)
class Verdict:
    """Args:
        word: go, wait or repair.
        text: with go the sentence for the pull request, with wait the reason, with repair what to do.
        findings: what the reader found.
    """

    word: str
    text: str
    findings: tuple

    def raw(self):
        """Returns:
            It as a dict.
        """
        return {"verdict": self.word, "text": self.text, "findings": [each.raw() for each in self.findings]}


class Door:
    def __init__(self, store, tables, say, now):
        """Args:
            store: the open store.
            tables: the models and the settings.
            say: asks one model and gives back what it wrote.
            now: Unix time.
        """
        self.store = store
        self.known = tables.models
        self.settings = tables.settings
        self.say = say
        self.now = now

    def read(self, ask):
        """Args:
            ask: a commit, what it goes to, its name and its purpose.

        Returns:
            Whether the change may go out. Only the word go is a yes.

        Raises:
            AskError: the ask itself is wrong.
            SettingsError: something is not set up.
        """
        change.check(ask)
        try:
            if not self.settings.on:
                raise Waits("The owner has not switched on the second reader yet.")
            with self.store.alone():
                kept = self.store.answer(ask)
                if kept is None or not self.holds(kept):
                    kept = self.fresh(ask)
                    self.store.keep(ask, kept)
                verdict = self.judge(ask, kept)
        except Waits as reason:
            verdict = Verdict(WAIT, str(reason), ())
        self.store.note(ask.name, self.now, verdict.text if verdict.word == WAIT else "")
        return verdict

    def holds(self, kept):
        """Args:
            kept: what was found earlier.

        Returns:
            Whether it still counts. What holds a change back always does, a yes only from a model that may read it today.

        Raises:
            Waits: the table names no reader for it any more.
        """
        if any(each.grade == answer.STOP for each in kept.findings):
            return True
        return kept.reader in {each.name for each in table.readers(self.known, kept.writers)}

    def too_often(self, ask):
        """Args:
            ask: names the change.

        Raises:
            Waits: it was mended as often as it may be, and something was still wrong.
        """
        if self.store.held(ask.name) > self.settings.repairs:
            raise Waits(f"The second reader still finds a fault after {self.settings.repairs} repairs.")

    def fresh(self, ask):
        """Args:
            ask: a commit nobody read yet.

        Returns:
            What a model of another maker found.

        Raises:
            Waits: nobody may or can read it now.
        """
        self.too_often(ask)
        found = change.read(ask, self.settings.rules)
        others = table.readers(self.known, found.writers)
        asked = question.ask(found, ask.commit, ask.purpose, self.settings.largest_question)
        reasons = []
        for model in others:
            self.store.ask(model.name, self.now, self.settings.most_a_day)
            try:
                findings = answer.read(self.say(model, asked.text, self.settings), asked)
            except answer.NoAnswer as reason:
                reasons.append(f"{model.name}: {reason}")
                continue
            return Kept(model.name, found.writers, tuple(findings))
        raise Waits(f"No AI of another maker gave a usable answer ({'; '.join(reasons)}).")

    def judge(self, ask, kept):
        """Args:
            ask: the commit.
            kept: what was found in it.

        Returns:
            go or repair.

        Raises:
            Waits: it was mended often enough.
        """
        if any(each.grade == answer.STOP for each in kept.findings):
            self.too_often(ask)
            text = 'Mend what is marked "stop", in a new commit of the same change, and ask again.'
            return Verdict(REPAIR, text, kept.findings)
        text = (
            f"An AI wrote this change ({', '.join(kept.writers)}), "
            f"and an AI of another maker read it before it was sent ({kept.reader})."
        )
        return Verdict(GO, text, kept.findings)

    def report(self):
        """Returns:
            One line for each change that waits, for the daily report.
        """
        since = self.now - self.settings.hours_waiting * 3600
        return [f"{name} waits: {reason}" for name, reason in self.store.waiting(since)]
