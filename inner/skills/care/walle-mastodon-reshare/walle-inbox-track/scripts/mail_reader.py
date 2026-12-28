import base64
import json
import urllib.request
from datetime import datetime, timedelta, timezone

import channels

api = channels.mastodon_login.api
SERVER = "https://mail.veen.world"
WEBMAIL = "https://webmail.veen.world/"
ENTRY = "Mail/read"
ABSENT = "Could not find entry"
WINDOW = timedelta(days=7)
NEWEST = 100
TIMEOUT = 10
TRIES = 3
NOISE = ("notifications@github.com",)
USING = ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"]
MACHINE_HEADERS = ("header:Auto-Submitted:asRaw", "header:List-Id:asRaw", "header:Precedence:asRaw")
FIELDS = ["id", "from", "subject", "preview", "receivedAt", *MACHINE_HEADERS]
MACHINE_NAMES = ("noreply", "no-reply", "notifications", "mailer-daemon", "postmaster")


def wanted(since: str) -> dict:
    """Returns:
        The JMAP filter. Mass senders are left out by the server, or they would push the mail of people off the page.
    """
    noise = {"operator": "NOT", "conditions": [{"from": sender} for sender in NOISE]}
    return {"operator": "AND", "conditions": [{"after": since}, noise]}


def patiently(ask):
    """Args:
        ask: a request that only reads, so asking again is harmless.

    Returns:
        Its answer. The server sometimes leaves one request hanging and answers the next at once.
    """
    for _ in range(TRIES - 1):
        try:
            return ask()
        except api.sso_core.LoginError:
            continue
    return ask()


class Mailbox:
    def __init__(self, key: dict, opener) -> None:
        """Args:
            key: username and app password; the server lets this password read only.
            opener: follows no redirect, so the password never reaches another server.
        """
        pair = f"{key['username']}:{key['password']}".encode()
        self.address = key["username"]
        self._headers = {"Authorization": "Basic " + base64.b64encode(pair).decode(), "Content-Type": "application/json"}
        self._opener = opener

    def _read(self, path: str, body: bytes | None) -> dict:
        request = urllib.request.Request(SERVER + path, data=body, headers=self._headers)
        status, _, raw = patiently(
            lambda: api.sso_core.fetch(lambda: self._opener.open(request, timeout=TIMEOUT), SERVER + path)
        )
        if status != 200:
            raise api.ApiError(f"mail HTTP {status}")
        return json.loads(raw)

    def recent(self, since: str) -> list[dict]:
        account = self._read("/jmap/session", None)["primaryAccounts"][USING[1]]
        query = {
            "accountId": account, "filter": wanted(since), "limit": NEWEST,
            "sort": [{"property": "receivedAt", "isAscending": False}],
        }
        fetch = {
            "accountId": account, "properties": FIELDS,
            "#ids": {"resultOf": "q", "name": "Email/query", "path": "/ids"},
        }
        calls = {"using": USING, "methodCalls": [["Email/query", query, "q"], ["Email/get", fetch, "g"]]}
        name, answer, _ = self._read("/jmap/", json.dumps(calls).encode())["methodResponses"][-1]
        if name != "Email/get":
            raise api.ApiError("mail refused the request")
        return answer["list"]


def stored_key(access) -> str:
    """Args:
        access: the vault; it is only read here.

    Returns:
        The value of ENTRY.

    Raises:
        ApiError: the vault was read and holds no such entry, or an empty one.
        LoginError: the vault could not be read. The message leaves out the address of the vault.
    """
    try:
        value = access.vault.secret(ENTRY)
    except access.vault_error as error:
        reason = str(error).rpartition(": ")[2]
        if reason.startswith(ABSENT):
            raise api.ApiError(f"no vault entry {ENTRY}") from None
        raise api.sso_core.LoginError(f"cannot read the vault: {reason}") from None
    except OSError as error:
        raise api.sso_core.LoginError(f"cannot read the vault: {type(error).__name__}") from None
    if not value:
        raise api.ApiError(f"empty vault entry {ENTRY}")
    return value


def connect() -> Mailbox:
    access = api.vault_access()
    value = patiently(lambda: stored_key(access))
    return Mailbox(json.loads(value), api.sso_core.make_opener())


def is_machine(mail: dict, sender: str) -> bool:
    return any(mail[name] for name in MACHINE_HEADERS) or sender.split("@")[0] in MACHINE_NAMES


def item(mail: dict, sender: str) -> channels.Item:
    """Returns:
        The mail as an item. A sender address can be forged, so the author carries a prefix and never
        counts as the operator or a household agent.
    """
    return channels.Item(
        key=f"mail:{mail['id']}",
        channel="mail",
        kind="mail",
        author=f"mail:{sender}",
        bot=is_machine(mail, sender),
        text=f"{mail['subject']} {mail['preview']}",
        url=WEBMAIL,
        reply_to=mail["id"],
        created=mail["receivedAt"],
        public=False,
        own=False,
        tagged=False,
    )


def collect():
    mailbox = connect()
    since = (datetime.now(timezone.utc) - WINDOW).strftime("%Y-%m-%dT%H:%M:%SZ")
    for mail in mailbox.recent(since):
        if mail["from"]:
            sender = mail["from"][0]["email"].lower()
            if sender != mailbox.address:
                yield item(mail, sender)
