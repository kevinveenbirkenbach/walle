import hashlib
import importlib
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "walle-matrix-login"))

login = importlib.import_module("login")
sso_core = importlib.import_module("sso_core")

KEY_NAME = "MATRIX_ACCESS_TOKEN"
KEY_ENTRY = "Matrix"
BUSY = 429
TRIES = 4
PAUSE = 5
LONGEST_PAUSE = 15
PAGES = 50


class MatrixError(Exception):
    pass


def key_from(environ):
    """Args:
        environ: the process environment. The timetable takes the Matrix key out of it, so then the vault gives it.

    Returns:
        The access key. Never print it.

    Raises:
        MatrixError: there is none; the message holds no detail.
    """
    if environ.get(KEY_NAME):
        return environ[KEY_NAME]
    try:
        store = login.load_store(login.PLUGIN_DIR)
        vault = store.Vault(store.Settings(login.vault_environment(environ)))
        key = login.VaultAccess(vault, store.VaultError).token(KEY_ENTRY)
    except Exception as error:
        raise MatrixError(f"the vault gives no key: {type(error).__name__}") from None
    if not key:
        raise MatrixError(f"the vault entry {KEY_ENTRY} gives no key")
    return key


def pause_after(answer):
    if answer and isinstance(answer.get("retry_after_ms"), int):
        return min(answer["retry_after_ms"] / 1000, LONGEST_PAUSE)
    return PAUSE


def room_path(room):
    return f"rooms/{quote(room, safe='')}"


class Client:
    def __init__(self, server, key):
        """Args:
            server: https address of the Matrix server that the deploy set.
            key: the access key.
        """
        self.server = server
        self._key = key

    def _call(self, path, body, method):
        url = f"{self.server}/_matrix/client/{path}"
        for turn in range(TRIES):
            try:
                status, answer = sso_core.request(url, body, {"Authorization": f"Bearer {self._key}"}, method)
            except sso_core.LoginError as error:
                raise MatrixError(str(error)) from None
            if status != BUSY:
                break
            if turn < TRIES - 1:
                time.sleep(pause_after(answer))
        return status, answer

    def get(self, path):
        status, answer = self._call(path, None, "GET")
        if status != 200 or answer is None:
            raise MatrixError(f"the Matrix server answered HTTP {status}")
        return answer

    def whoami(self):
        return self.get("v3/account/whoami")["user_id"]

    def is_member(self, room, person):
        state = self.get(f"v3/{room_path(room)}/state/m.room.member/{quote(person, safe='')}")
        return state.get("membership") == "join"

    def event(self, room, event):
        found = self.get(f"v3/{room_path(room)}/event/{quote(event, safe='')}")
        if found.get("event_id") != event or found.get("room_id") != room:
            raise MatrixError("the Matrix server answered with another message")
        return found

    def relations(self, room, event, kind):
        """Args:
            room: ID of the room.
            event: ID of the message that the others point to.
            kind: kind of the relation, and the type of the events when it is given.

        Returns:
            Every event that points to it, from all pages, each once.

        Raises:
            MatrixError: a page is missing, so that nobody counts half of the answers.
        """
        path = f"v1/{room_path(room)}/relations/{quote(event, safe='')}/{kind}"
        found, query = {}, {"dir": "f", "limit": 100}
        for _ in range(PAGES):
            page = self.get(f"{path}?{urlencode(query)}")
            found |= {each["event_id"]: each for each in page["chunk"]}
            if not page.get("next_batch"):
                return list(found.values())
            query["from"] = page["next_batch"]
        raise MatrixError("the list of reactions does not end")

    def react(self, room, event, emoji):
        """Args:
            room: ID of the room.
            event: ID of the message that gets the emoji.
            emoji: the emoji. The same one on the same message always has the same transaction ID.
        """
        number = hashlib.sha256("\n".join((room, event, emoji)).encode()).hexdigest()[:32]
        relation = {"rel_type": "m.annotation", "event_id": event, "key": emoji}
        path = f"v3/{room_path(room)}/send/m.reaction/walle-choice-{number}"
        status, answer = self._call(path, {"m.relates_to": relation}, "PUT")
        is_there = bool(answer) and answer.get("errcode") == "M_DUPLICATE_ANNOTATION"
        if status != 200 and not is_there:
            raise MatrixError(f"the Matrix server refused a reaction with HTTP {status}")
