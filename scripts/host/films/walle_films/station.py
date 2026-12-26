import hashlib
import json
import shutil
import time
from datetime import UTC, datetime

from walle_films import box
from walle_films.order import DONE, NAME, SUMS, Incomplete, Refused, read, take

PIECE = 500
MOST = {"tries": 3, "looks": 36}
FAILED = "FEHLER.txt"
FILM, REPORT = "bilder.mp4", "protokoll.json"


def say(sentence):
    print(sentence, flush=True)


def sum_of(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class Station:
    def __init__(self, cloud, work, wait):
        """Args:
            cloud: folder that holds auftraege and ergebnisse.
            work: folder on this computer for copies and pieces.
            wait: gives the reason why nothing is rendered now, or nothing.
        """
        self.orders, self.results = cloud / "auftraege", cloud / "ergebnisse"
        self.work, self.wait = work, wait

    def waiting(self):
        """Returns:
            The names of the finished orders without an answer, the oldest first.
        """
        names = sorted(each.name for each in self.orders.iterdir() if NAME.fullmatch(each.name))
        return [name for name in names if (self.orders / name / DONE).is_file() and not self.answered(name)]

    def answered(self, name):
        return any((self.results / name / end).exists() for end in (DONE, FAILED))

    def turn(self):
        for name in self.waiting():
            reason = self.wait()
            if reason:
                say(f"waiting with {name}: {reason}")
                return
            try:
                if not self.make(name):
                    return
            except OSError as error:
                say(f"{name} stays: {error}")

    def make(self, name):
        """Args:
            name: of an order.

        Returns:
            Whether the next order may come; not so when the laptop has to wait.
        """
        home = self.work / name
        try:
            order = self.fetch(name, home)
            if not self.pieces(home, order):
                return False
            box.join(home / "pieces", order, home / FILM)
        except Refused as error:
            self.refuse(name, str(error))
        except Incomplete as error:
            self.count(name, f"unvollständig: {error}", "looks")
        except box.PageFailed as error:
            self.count(name, str(error), "tries")
        else:
            self.publish(name, home, order)
        return True

    def fetch(self, name, home):
        copy, sums = home / "order", self.orders / name / SUMS
        if copy.exists() and not (sums.is_file() and sum_of(sums) == sum_of(copy / SUMS)):
            shutil.rmtree(home)
        if not copy.exists():
            draft = home / "draft"
            shutil.rmtree(draft, ignore_errors=True)
            draft.mkdir(parents=True)
            take(self.orders / name, draft)
            read(draft)
            draft.rename(copy)
        (home / "pieces").mkdir(exist_ok=True)
        return read(copy)

    def pieces(self, home, order):
        """Args:
            home: folder of the order on this computer.
            order: its values.

        Returns:
            Whether all pieces are there; pieces of an earlier look are kept.
        """
        for first in range(order.first, order.last + 1, PIECE):
            target = home / "pieces" / f"{first:07}.h264"
            if target.exists():
                continue
            reason = self.wait()
            if reason:
                say(f"{home.name} pauses before picture {first}: {reason}")
                return False
            last, start = min(first + PIECE - 1, order.last), time.monotonic()
            box.render(home / "order", order, (first, last), target)
            say(f"{home.name}: pictures {first} to {last} in {time.monotonic() - start:.0f} seconds")
        return True

    def count(self, name, reason, kind):
        """Args:
            name: of the order.
            reason: why it did not work this time.
            kind: tries or looks, which are counted on their own.
        """
        book = self.work / name / kind
        with book.open("a", encoding="utf-8") as page:
            page.write(reason + "\n")
        say(f"{name} failed: {reason}")
        if len(book.read_text(encoding="utf-8").splitlines()) >= MOST[kind]:
            self.refuse(name, reason)

    def result(self, name):
        folder = self.results / name
        folder.mkdir(parents=True, exist_ok=True)
        links = any(each.is_symlink() for each in folder.iterdir())
        if links or folder.resolve() != self.results.resolve() / name:
            raise OSError(f"{folder} leads to another place")
        return folder

    def refuse(self, name, reason):
        (self.result(name) / FAILED).write_text(reason + "\n", encoding="utf-8")
        shutil.rmtree(self.work / name, ignore_errors=True)
        say(f"{name} refused: {reason}")

    def publish(self, name, home, order):
        folder = self.result(name)
        report = {
            "auftrag": name,
            "auftrag_sha256sums": sum_of(home / "order" / SUMS),
            "erstes_bild": order.first,
            "letztes_bild": order.last,
            "bilder": order.pictures,
            "bilder_pro_sekunde": order.rate,
            "breite": order.width,
            "hoehe": order.height,
            "fertig_um": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        (home / REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        for file in (FILM, REPORT):
            shutil.copyfile(home / file, folder / file)
        sums = "".join(f"{sum_of(home / file)}  {file}\n" for file in (FILM, REPORT))
        (folder / SUMS).write_text(sums, encoding="utf-8")
        (folder / DONE).touch()
        shutil.rmtree(home)
        say(f"{name} is done: {order.pictures} pictures")
