import re

from walle_selfcare.memory import table, use, words
from walle_selfcare.pi.box import SOON, Box
from walle_selfcare.shell import CommandError, note

STOPS = "run/walle-memory/stops"
READ = ["find", "/run", "-maxdepth", "2", "-path", f"/{STOPS}", "-exec", "cat", "{}", "+"]
MOSTS = "run/walle-memory/most"
READ_MOSTS = ["find", "/run", "-maxdepth", "3", "-path", f"/{MOSTS}/*", "-exec", "cat", "{}", "+"]
SHORT_RUN = re.compile(r"([a-z0-9@-]{1,40}) ([0-9]{1,6}) ([0-9]{1,6})")
LINE = re.compile(r"[0-9]+\.[0-9]+ ([0-9]{1,3}) ([a-z0-9@-]{1,40})( later| restart|)")
LAST = 200
OFF = 3
MOST = "memory most"
HIGH = "memory high"
WEEKLY = "memory week"
HEARD = "memory heard"
ASKED = "memory asked"
SHORTLY = 600
HOUR = 3600
DAY = 86400
WEEK = 7 * DAY


def key(row):
    """Args:
        row: a line of the table.

    Returns:
        Its name in the value file. The groups have one name in every place.
    """
    return f"{row.program} {row.place}"


def fresh(days, today):
    """Args:
        days: highest MiB by day.
        today: number of this day.

    Returns:
        Those of the last seven days.
    """
    return {day: most for day, most in days.items() if 0 <= today - int(day) < WEEK // DAY}


class Programs:
    def __init__(self, look):
        """Args:
            look: the look of this minute; it holds place, store, topics and boot.
        """
        self.place = look.place
        self.store = look.store
        self.topics = look.topics
        self.boot = look.boot
        self.now = look.topics.now
        self.rows = table.rows()

    def run(self, seen):
        """Args:
            seen: what use.look returned.
        """
        self.keep(seen)
        self.learn()
        self.warn(seen)
        self.week()
        self.hear()

    def kept(self, name):
        """Args:
            name: name of a kept state.

        Returns:
            Its value, empty when it was never put.
        """
        value = self.store.get(name)
        return {} if value is None else value

    def keep(self, seen):
        """Args:
            seen: what use.look returned; the highest number of each day stays for a week.
        """
        most, today = self.kept(MOST), self.now // DAY
        for one in seen:
            days = most.setdefault(key(one.row), {})
            days[str(today)] = max(sum(one.takes), days.setdefault(str(today), 0))
        self.store.put(MOST, {name: fresh(days, today) for name, days in most.items()})

    def learn(self):
        files = sorted((self.place.root / MOSTS).glob("*"))
        self.take("pi", "".join(path.read_text(encoding="ascii") for path in files))
        asked = self.store.get(ASKED)
        if asked is not None and 0 <= self.now - asked < HOUR:
            return
        self.store.put(ASKED, self.now)
        running = use.boxes(self.place)
        for place, name in table.INSIDE.items():
            text = self.ask(running[name], READ_MOSTS) if name in running else None
            if text is not None:
                self.take(place, text)

    def take(self, place, text):
        """Args:
            place: pi, box or home.
            text: program, day and MiB, one line each. A box is not trusted, so only names of the table count.
        """
        most, today = self.kept(MOST), self.now // DAY
        rows = {row.program: row for row in self.rows if row.kind == table.SERVICE and row.place == place}
        for match in filter(None, map(SHORT_RUN.fullmatch, text.splitlines())):
            if match[1] in rows:
                days = most.setdefault(key(rows[match[1]]), {})
                days[match[2]] = max(int(match[3]), days.setdefault(match[2], 0))
        self.store.put(MOST, {name: fresh(days, today) for name, days in most.items()})

    def ask(self, box, words_of_box):
        """Args:
            box: a running box.
            words_of_box: a command that only reads.

        Returns:
            What it wrote, None when the box gives no answer.
        """
        try:
            return Box(box.instance, box.project).inside(words_of_box, SOON, "")
        except CommandError as error:
            note(f"cannot read the memory of {box.instance}: {error}")
            return None

    def warn(self, seen):
        """Args:
            seen: what use.look returned. Who takes more than nine tenths is told once a day.
        """
        high = self.kept(HIGH)
        for one in seen:
            for takes, limit in zip(one.takes, one.limits, strict=True):
                if limit is not None and takes * 10 > limit * 9:
                    high[key(one.row)] = self.now
                    self.topics.once(f"{key(one.row)} is tight", words.tight(one.row, takes, limit), DAY)
        self.store.put(HIGH, high)

    def week(self):
        begun = self.store.get(WEEKLY)
        if begun is None or begun > self.now:
            self.store.put(WEEKLY, self.now)
            return
        if self.now - begun < WEEK:
            return
        high = self.kept(HIGH)
        rows = [row for row in self.rows if key(row) in high and high[key(row)] >= begun]
        if rows:
            self.topics.once("week of memory", words.week(rows), 0)
        self.store.put(WEEKLY, self.now)

    def hear(self):
        heard = self.kept(HEARD)
        if not heard or heard["boot"] != self.boot:
            heard = {"boot": self.boot, "full": {}, "kills": {}, "lines": {}}
        path = self.place.root / STOPS
        self.read("pi", path.read_text(encoding="ascii") if path.exists() else "", heard["lines"])
        running = use.boxes(self.place)
        for row in self.rows:
            if row.kind == table.BOX and row.program in running:
                self.full(row, self.place.root / running[row.program].folder, heard["full"])
        for place, name in table.INSIDE.items():
            if name in running:
                self.listen(place, running[name], heard)
        self.store.put(HEARD, heard)

    def full(self, row, folder, counts):
        """Args:
            row: a box.
            folder: its group of the kernel.
            counts: how often each box reached its own limit until the last look; gets the new number.
        """
        try:
            count = use.counters(folder / "memory.events.local")["oom"]
        except OSError:
            return
        if count > counts.setdefault(row.program, 0):
            self.topics.once(f"{key(row)} is full", words.full(row), HOUR)
        counts[row.program] = count

    def listen(self, place, box, heard):
        """Args:
            place: box or home.
            box: the running box; it is asked only when the kernel ended something in it.
            heard: what is known since this start. A stop is written down a moment after the kernel
                counted it, so the box is asked in two looks.
        """
        try:
            kills = use.counters(self.place.root / box.folder / "memory.events")["oom_kill"]
        except OSError:
            return
        before, last = heard["kills"].setdefault(place, [0, 0])
        if kills == before == last:
            return
        text = self.ask(box, READ)
        if text is None:
            return
        self.read(place, text, heard["lines"])
        heard["kills"][place] = [last, kills]

    def read(self, place, text, known):
        """Args:
            place: pi, box or home.
            text: one line per stop. A box is not trusted, so only names of the table count.
            known: lines of the last look by place; gets the new ones.
        """
        lines = text.splitlines()[-LAST:]
        before = known.setdefault(place, [])
        rows = {row.program: row for row in self.rows if row.kind == table.SERVICE and row.place == place}
        for line in lines:
            match = LINE.fullmatch(line)
            if match and match[2] in rows and line not in before:
                self.tell(rows[match[2]], int(match[1]), match[3].strip())
        known[place] = [line for line in lines if LINE.fullmatch(line)]

    def tell(self, row, count, back):
        """Args:
            row: a program that was stopped.
            count: how often in this hour.
            back: empty when systemd starts it again now, else later or restart.
        """
        if count == 1:
            self.topics.once(f"{key(row)} was stopped", words.first(row, back), HOUR)
        elif count >= OFF and row.guard == table.YES:
            self.topics.once(f"{key(row)} comes back", words.guard(row), HOUR)
        elif count >= OFF and row.unit != table.NOTHING:
            self.topics.once(f"{key(row)} stays off", words.off(row), SHORTLY)
