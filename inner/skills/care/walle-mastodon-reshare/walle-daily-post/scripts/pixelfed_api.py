import importlib
import json
import sys
import time
import urllib.parse
import uuid

sys.path.append("/opt/data/skills/charter/care/walle-mastodon-login/scripts")

mastodon_login = importlib.import_module("mastodon_login")
account_api = mastodon_login.api
sso_core, signin = account_api.sso_core, account_api.login.signin
LoginError = sso_core.LoginError
SERVER = "https://picture.veen.world"
USERNAME = "walle"
KEY_ENTRY = "Pixelfed/api"
SCOPES = "read write"
RETURN = SERVER + "/walle-scripts"
CONSENT = mastodon_login.CONSENT_PATH
SSO_START = "/auth/oidc/start"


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


class Client(account_api.Client):
    server = SERVER

    def account(self) -> dict:
        account = self.get("v1/accounts/verify_credentials")
        if account["username"] != USERNAME:
            raise account_api.ApiError("the key belongs to another account")
        return account

    def recent(self) -> list[dict]:
        return self.get(f"v1/accounts/{self.account()['id']}/statuses", limit=20)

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
        media = self._send("v1/media", body, {"Content-Type": kind})["id"]
        return self.post("v1/statuses", key, {"status": text, "media_ids": [media], "visibility": "public"})


def code_in(url: str) -> str | None:
    if url.startswith(RETURN + "?"):
        return urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["code"][0]
    return None


def pixelfed_step(browser, page, client_id: str, start: str):
    fields = mastodon_login.consent_fields(page, client_id)
    if fields:
        return browser.navigate(SERVER + CONSENT, fields)
    at_login = urllib.parse.urlsplit(page.url).path == "/login"
    return browser.navigate(SERVER + SSO_START if at_login else start)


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
    client = app["client_id"]
    query = {"response_type": "code", "client_id": client, "redirect_uri": RETURN, "scope": SCOPES}
    start = f"{SERVER}{CONSENT}?{urllib.parse.urlencode(query)}"
    steps = signin.SignIn(browser, credentials, clock)
    code = mastodon_login.follow(steps, start, code_in, lambda page: pixelfed_step(browser, page, client, start))
    secret = {"client_id": app["client_id"], "client_secret": app["client_secret"]}
    grant = {"grant_type": "authorization_code", "code": code, "redirect_uri": RETURN}
    token = ask("/oauth/token", {**secret, **grant})["access_token"]
    Client(token, sso_core.make_opener()).account()
    access.vault.set_secrets("pixelfed-login", {KEY_ENTRY: json.dumps({"access_token": token})})


def connect() -> Client:
    value = account_api.vault_access().token(KEY_ENTRY)
    if not value:
        raise account_api.ApiError("no Pixelfed key is stored; run pixelfed_api.py once")
    return Client(json.loads(value)["access_token"], sso_core.make_opener())


def main() -> int:
    try:
        sign_in(account_api.vault_access(), sso_core.Clock(time.time, time.sleep))
        connect().account()
    except (LoginError, account_api.ApiError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"FAIL: unexpected {type(error).__name__}; no detail is printed", file=sys.stderr)
        return 1
    print(f"OK: the key works and is stored in the vault entry {KEY_ENTRY}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
