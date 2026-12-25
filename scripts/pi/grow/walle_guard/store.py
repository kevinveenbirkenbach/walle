import json
import os

NOBODY = {"main": "", "at": 0, "alone": False, "again": False}
EMPTY = {
    "off": 0,
    "why": "",
    "begun": 0,
    "good": "",
    "well": True,
    "differs": 0,
    "main": "",
    "live": [],
    "trial": None,
    "failed": [],
    "single": [],
    "suspect": NOBODY,
    "green": {},
    "waits": {},
    "grown": [],
    "ready": 0,
    "switched": 0,
    "told": [],
    "outbox": [],
    "news": "",
    "report": None,
}


class Store:
    def __init__(self, folder):
        """Args:
            folder: where the memory of this program lies. When a broken disk made it unreadable, everything begins anew,
                so that make grow-off works all the same.
        """
        self.path = folder / "state.json"
        try:
            self.values = EMPTY | json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, TypeError, ValueError):
            self.values = dict(EMPTY)

    def __getitem__(self, key):
        return self.values[key]

    def keep(self, **news):
        """Args:
            news: values that change; written so that a power cut leaves the old file or the new one.
        """
        self.values |= news
        draft = self.path.with_suffix(".new")
        with draft.open("w", encoding="utf-8") as page:
            json.dump(self.values, page, indent=2, sort_keys=True)
            page.flush()
            os.fsync(page.fileno())
        os.replace(draft, self.path)
