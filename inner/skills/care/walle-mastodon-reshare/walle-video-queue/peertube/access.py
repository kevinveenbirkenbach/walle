import contextlib
import importlib
import sys
import time
import urllib.parse
import urllib.request
import uuid

import films

sys.path.append("/opt/data/skills/charter/care/walle-mastodon-login/scripts")

login = importlib.import_module("mastodon_login")
core, pages = login.sso_core, login.signin
PLUGIN = "auth-openid-connect"
USERNAME = "walle"
AGENT = {"User-Agent": "walle"}
PIECE_TIMEOUT = 180
PROOF = ("username", "externalAuthToken")


def multipart(form: dict) -> tuple[bytes, str]:
    """Args:
        form: the answer of films.form.

    Returns:
        The body and its content type.
    """
    edge = uuid.uuid4().hex
    rows = [(f'name="{name}"', value.encode()) for name, value in form["fields"]]
    for file in form["files"]:
        name = urllib.parse.quote(file["name"])
        rows.append((f'name="{file["field"]}"; filename="{name}"\r\nContent-Type: {file["type"]}', file["data"]))
    parts = [f"--{edge}\r\nContent-Disposition: form-data; {head}\r\n\r\n".encode() + data + b"\r\n" for head, data in rows]
    return b"".join(parts) + f"--{edge}--\r\n".encode(), f"multipart/form-data; boundary={edge}"


class Door:
    def __init__(self, token: str, opener) -> None:
        """Args:
            token: the access token. It stays in this object and is written nowhere.
            opener: follows no redirect, so the token never reaches another server.
        """
        self._token = token
        self._opener = opener

    def __call__(self, method: str, path: str, **more) -> dict:
        """Args:
            method: the HTTP method.
            path: the address below the server.
            more: headers, data as bytes, or form as films.form makes it.

        Returns:
            status, body, location and range of the answer.
        """
        url = films.ORIGIN + path
        core.require_origin(url, {core.https_origin(films.ORIGIN)})
        data, heads = more.get("data"), {**AGENT, **more.get("headers", {}), "Authorization": f"Bearer {self._token}"}
        if "form" in more:
            data, heads["Content-Type"] = multipart(more["form"])
        request = urllib.request.Request(url, data=data, headers=heads, method=method)
        status, found, body = core.fetch(lambda: self._opener.open(request, timeout=PIECE_TIMEOUT), url)
        return {"status": status, "body": body, "location": found.get("Location"), "range": found.get("Range")}


def asked(path: str, fields: dict | None) -> dict:
    """Args:
        path: the address below the API, asked without an access.
        fields: the form to send, None to only read.

    Raises:
        LoginError: the server refuses. The message never repeats its answer, which may hold a secret.
    """
    data = None if fields is None else urllib.parse.urlencode(fields).encode()
    status, answer = core.request(films.ORIGIN + films.API + path, data, AGENT)
    if status != 200 or answer is None:
        raise core.LoginError(f"{path} HTTP {status}")
    return answer


def start_address(config: dict) -> str:
    """Args:
        config: the public settings of PeerTube, which name the installed version of the sign-in.
    """
    found = [entry for entry in config["plugin"]["registeredExternalAuths"] if entry["name"] == PLUGIN]
    if len(found) != 1:
        raise core.LoginError("PeerTube does not offer the single sign-on")
    return f"{films.ORIGIN}/plugins/{PLUGIN}/{found[0]['version']}/auth/{found[0]['authName']}"


def code_form(parsed) -> tuple[str, dict] | None:
    """Returns:
        Address and fields of the form that hands the one-time code to PeerTube, None on any other page.
    """
    for form in parsed.forms:
        given = {entry["name"]: entry["value"] for entry in form["inputs"]}
        if form["action"].startswith(f"{films.ORIGIN}/plugins/{PLUGIN}/") and {"code", "state"} <= given.keys():
            return form["action"], {name: value for name, value in given.items() if name}
    return None


class SignIn(pages.SignIn):
    def advance(self, page, parsed):
        """Args:
            page: a page of the single sign-on.
            parsed: its parse_page result.

        Returns:
            The next page. A browser would send the form with the code by itself, here it is sent to PeerTube.
        """
        handover = code_form(parsed)
        return self.browser.navigate(*handover) if handover else super().advance(page, parsed)


def proof_in(url: str) -> str | None:
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    return url if url.startswith(films.ORIGIN + "/") and query.keys() >= set(PROOF) else None


def stranded(page):
    raise core.LoginError(f"PeerTube did not take the sign-in (HTTP {page.status})")


def proof(steps: SignIn, start: str) -> dict:
    """Returns:
        The one-time fields that PeerTube exchanges for an access.
    """
    address = login.follow(steps, start, proof_in, stranded)
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(address).query)
    return {name: query[name][0] for name in PROOF}


def new_token() -> str:
    """Returns:
        A fresh access token. Only the single sign-on account is read from the vault, and nothing is written there.
    """
    credentials = login.api.vault_access().account(login.api.SSO_ENTRY)
    browser = pages.Browser(core.make_opener(), films.ORIGIN, credentials.sso)
    steps = SignIn(browser, credentials, core.Clock(time.time, time.sleep))
    given = proof(steps, start_address(asked("config", None)))
    app = asked("oauth-clients/local", None)
    grant = {"grant_type": "password", "response_type": "code", "password": "", **given}
    return asked("users/token", {name: app[name] for name in ("client_id", "client_secret")} | grant)["access_token"]


@contextlib.contextmanager
def signed_in():
    """Yields:
        The Door of walle. Its access ends with the block, also when the block fails.
    """
    door = Door(new_token(), core.make_opener())
    try:
        if films.read(door, "users/me")["username"] != USERNAME:
            raise core.LoginError("the access belongs to another account")
        yield door
    finally:
        if not core.is_ended(lambda: door("POST", f"{films.API}users/revoke-token", data=b"")["status"]):
            print("WARN: PeerTube did not end the access. Tell the operator, then end this session in the account settings of PeerTube.", file=sys.stderr)
