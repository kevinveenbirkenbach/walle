import importlib

import ledger as ledgers
import turns


def words(texts: dict, language: str) -> dict:
    return texts[language] if language in texts else texts["en"]


def mark(entry: dict) -> str:
    return f"Nr. {entry['id']}"


def reply(entry: dict, texts: dict) -> str:
    """Returns:
        The fixed text of the template. Only the account and the address of the gallery are added.
    """
    return f"@{entry['author']} {words(texts, entry['language'])[entry['kind']]} {entry['url']}".strip()


def due(ledger, limits: dict, now: int) -> list[dict]:
    """Returns:
        What this run sends: at most one apology, and the answers this hour has room for.
    """
    ready = sorted(ledger.entries("ready"), key=lambda entry: (entry["closed"], entry["id"]))
    answers = [entry for entry in ready if entry["kind"] in turns.ANSWERS]
    apologies = [entry for entry in ready if entry["kind"] == "apology"]
    apologies = [item for item in apologies if turns.can_send_apology(ledger, item["author"], limits, now)]
    return apologies[:1] + answers[: turns.room(ledger, limits, now)]


class Desk:
    def __init__(self, ledger, texts: dict, now: int, hits) -> None:
        self.hits = hits
        self.ledger, self.texts, self.now = ledger, texts, now
        self.login = importlib.import_module("mastodon_login")
        self.pixelfed = importlib.import_module("pixelfed_api")
        self.errors = (self.login.api.ApiError, self.login.LoginError, ledgers.boards.Refused, OSError, ValueError, KeyError)

    def note(self, entry: dict, **facts) -> None:
        entry.update(facts)
        self.ledger.save()

    def is_public(self, client, entry: dict) -> bool:
        try:
            return client.get(f"v1/statuses/{entry['reply_to']}")["visibility"] == "public"
        except self.login.api.ApiError as error:
            if str(error).endswith("HTTP 404"):
                return False
            raise

    def answer(self, client, entry: dict) -> None:
        if self.hits(reply(entry, self.texts)):
            self.note(entry, status="held")
            return
        self.note(entry, step="reply", status="sending", answered=self.now)
        body = {
            "status": reply(entry, self.texts), "in_reply_to_id": entry["reply_to"], "visibility": "unlisted",
            "language": entry["language"] if entry["language"] in self.texts else "en",
        }
        client.post("v1/statuses", f"walle-question-{entry['id']}", body)
        self.note(entry, status="done")

    def send(self, entry: dict) -> None:
        """Args:
            entry: a ready one. Before each write the ledger notes it, so a write is never done a second time.
        """
        client = self.login.connect()
        if not self.is_public(client, entry):
            self.note(entry, status="withdrawn")
            return
        if entry["kind"] == "gallery":
            pictures = self.pixelfed.connect()
            job = {"caption": self.ledger.folder(entry) / "caption.txt", "url": mark(entry), "cards": entry["cards"]}
            self.note(entry, step="gallery", status="sending", answered=self.now)
            galleries = importlib.import_module("gallery")
            self.note(entry, url=galleries.post(self.pixelfed, pictures, f"question-{entry['id']}", job)["url"])
        elif entry["kind"] == "refusal":
            entry["answered"] = self.now
        self.answer(client, entry)

    def recover(self, entry: dict) -> None:
        """Args:
            entry: one whose sending broke off. It is only looked for; when it is not found, a person decides.
        """
        if entry["step"] == "gallery":
            found = [post for post in self.pixelfed.connect().recent() if mark(entry) in post["content"]]
            if found:
                self.note(entry, url=found[0]["url"])
                self.answer(self.login.connect(), entry)
                return
        self.note(entry, status="held")
        text = f"⚠️ Antwort {entry['id']}: Schritt {entry['step']} ist unklar. Bitte nachsehen, ich sende nicht noch einmal."
        self.ledger.tell(f"held {entry['id']}", text, self.now)

    def blocked(self, entry: dict) -> bool:
        if self.hits(reply(entry, self.texts)):
            return True
        if entry["kind"] != "gallery":
            return False
        caption = (self.ledger.folder(entry) / "caption.txt").read_text(encoding="utf-8")
        parts = [caption, *entry["visible"], *(card["alt"] for card in entry["cards"])]
        return any(self.hits(part) for part in parts)

    def attempt(self, action, entry: dict) -> None:
        try:
            if self.blocked(entry):
                self.note(entry, status="held")
                return
            action(entry)
        except self.errors as error:
            text = f"⚠️ Fragen-Galerie: Senden gestört ({type(error).__name__})."
            self.ledger.tell("send", text, self.now)


def hide_previews(ledger) -> None:
    for item in ledger.entries("ready", "sending"):
        if item.get("publish") is not True:
            item.update(status="shown")


def step(ledger, settings: dict, texts: dict, now: int, hits) -> None:
    """Args:
        ledger: the ledger.
        settings: settings.toml; without publish the entries are only marked as shown.
        texts: texts.toml.
        now: the time of this run.
        hits: checks the outgoing text against the current list.
    """
    if settings["publish"]:
        hide_previews(ledger)
    broken = ledger.entries("sending")
    ready = due(ledger, settings["limits"], now)
    if not settings["publish"]:
        for entry in ready:
            entry.update(status="shown", answered=now)
        return
    if not broken and not ready:
        return
    desk = Desk(ledger, texts, now, hits)
    for entry in broken:
        desk.attempt(desk.recover, entry)
    for entry in ready:
        desk.attempt(desk.send, entry)
