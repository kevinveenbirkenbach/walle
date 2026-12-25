import importlib
import json
import sys
import time
import urllib.parse
import urllib.request
import uuid

sys.path.append("/opt/data/skills/charter/care/walle-mastodon-login/scripts")

account_api = importlib.import_module("account_api")
sso_core, signin = account_api.sso_core, account_api.login.signin
LoginError = sso_core.LoginError
SERVER = "https://picture.veen.world"
USERNAME = "walle"
KEY_ENTRY = "Pixelfed/api"
SCOPES = "read write"
RETURN = SERVER + "/walle-scripts"
CONSENT = "/oauth/authorize"
SSO_START = "/auth/oidc/start"
MAX_STEPS = 10


class PixelfedError(Exception):
    pass


def form_data(fields: dict, picture: bytes) -> tuple[bytes, str]:
    """Returns:
        The multipart body with one JPEG and its content type.
    """
    mark = uuid.uuid4().hex
    parts = [
        f'--{mark}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields.items()
    ]
    head = f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="picture.jpg"\r\n'
    parts += [head.encode() + b"Content-Type: image/jpeg\r\n\r\n", picture, f"\r\n--{mark}--\r\n".encode()]
    return b"".join(parts), f"multipart/form-data; boundary={mark}"


class Client:
    def __init__(self, token: str, opener) -> None:
        """Args:
            token: the access token.
            opener: follows no redirect, so the token never reaches another server.
        """
        self._token = token
        self._opener = opener

    def _send(self, path: str, body: bytes | None = None, headers: dict | None = None):
        url = f"{SERVER}/api/v1/{path}"
        sent = {"Authorization": f"Bearer {self._token}", "User-Agent": "walle", "Accept": "application/json"}
        request = urllib.request.Request(url, data=body, headers={**sent, **(headers or {})})
        status, _, raw = sso_core.fetch(lambda: self._opener.open(request, timeout=sso_core.REQUEST_TIMEOUT), url)
        if status != 200:
            raise PixelfedError(f"{path.split('?')[0]} HTTP {status}")
        return json.loads(raw)

    def account(self) -> dict:
        account = self._send("accounts/verify_credentials")
        if account["username"] != USERNAME:
            raise PixelfedError("the key belongs to another account")
        return account

    def recent(self) -> list[dict]:
        return self._send(f"accounts/{self.account()['id']}/statuses?limit=20")

    def publish(self, picture: bytes, alt: str, text: str, key: str) -> dict:
        """Args:
            picture: a JPEG.
            alt: what the picture shows, for people who cannot see it.
            text: the caption, at most 500 characters.
            key: the same key never posts twice within a short time.

        Returns:
            The new post.
        """
        body, kind = form_data({"description": alt}, picture)
        media = self._send("media", body, {"Content-Type": kind})["id"]
        status = json.dumps({"status": text, "media_ids": [media], "visibility": "public"}).encode()
        return self._send("statuses", status, {"Content-Type": "application/json", "Idempotency-Key": key})


def code_in(url: str) -> str | None:
    if url.startswith(RETURN + "?"):
        return urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["code"][0]
    return None


def consent_fields(page, client_id: str) -> dict | None:
    for form in signin.parse_page(page.body).forms:
        fields = {field["name"]: field["value"] for field in form["inputs"] if field["name"]}
        ours = "client_id" in fields and fields["client_id"] == client_id
        if ours and "_method" not in fields and form["action"].endswith(CONSENT):
            return fields
    return None


def authorization_code(browser, credentials, clock, client_id: str) -> str:
    """Args:
        browser: the signin.Browser, pinned to Pixelfed and the single sign-on.
        credentials: the account; signin sends them to the single sign-on only.
        clock: the sso_core.Clock.
        client_id: our registered app.

    Returns:
        The one-time code that is exchanged for the key.
    """
    query = {"response_type": "code", "client_id": client_id, "redirect_uri": RETURN, "scope": SCOPES}
    start = f"{SERVER}{CONSENT}?{urllib.parse.urlencode(query)}"
    steps = signin.SignIn(browser, credentials, clock)
    page = browser.navigate(start)
    for _ in range(MAX_STEPS):
        if code := code_in(page.url):
            return code
        if sso_core.https_origin(page.url) == browser.sso:
            page = steps.advance(page, signin.parse_page(page.body))
        elif fields := consent_fields(page, client_id):
            page = browser.navigate(SERVER + CONSENT, fields)
        elif urllib.parse.urlsplit(page.url).path == "/login":
            page = browser.navigate(SERVER + SSO_START)
        else:
            page = browser.navigate(start)
    raise LoginError("the sign-in did not end after the expected steps")


def ask(path: str, body: dict) -> dict:
    status, answer = sso_core.request(SERVER + path, body, {"User-Agent": "walle", "Accept": "application/json"}, "POST")
    if status != 200 or answer is None:
        raise LoginError(f"{path} HTTP {status}")
    return answer


def sign_in(access, clock) -> None:
    """Args:
        access: the vault; only the single sign-on account is read and only KEY_ENTRY is written.
        clock: the sso_core.Clock.
    """
    app = ask("/api/v1/apps", {"client_name": "Walle scripts", "redirect_uris": RETURN, "scopes": SCOPES})
    credentials = access.account(account_api.SSO_ENTRY)
    browser = signin.Browser(sso_core.make_opener(), SERVER, credentials.sso)
    code = authorization_code(browser, credentials, clock, app["client_id"])
    secret = {"client_id": app["client_id"], "client_secret": app["client_secret"]}
    grant = {"grant_type": "authorization_code", "code": code, "redirect_uri": RETURN}
    token = ask("/oauth/token", {**secret, **grant})["access_token"]
    Client(token, sso_core.make_opener()).account()
    access.vault.set_secrets("pixelfed-login", {KEY_ENTRY: json.dumps({"access_token": token})})


def connect() -> Client:
    value = account_api.vault_access().token(KEY_ENTRY)
    if not value:
        raise PixelfedError("no Pixelfed key is stored; run pixelfed_api.py once")
    return Client(json.loads(value)["access_token"], sso_core.make_opener())


def main() -> int:
    try:
        sign_in(account_api.vault_access(), sso_core.Clock(time.time, time.sleep))
        connect().account()
    except (LoginError, PixelfedError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"FAIL: unexpected {type(error).__name__}; no detail is printed", file=sys.stderr)
        return 1
    print(f"OK: the key works and is stored in the vault entry {KEY_ENTRY}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
