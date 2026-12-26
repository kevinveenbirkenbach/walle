import json
import re
import sys
import time
import urllib.parse
from html import unescape
from pathlib import Path

import account_api as api

signin, sso_core = api.login.signin, api.sso_core
LoginError = sso_core.LoginError
SCOPES = "read:accounts read:notifications read:search read:statuses write:statuses"
OUT_OF_BAND = "urn:ietf:wg:oauth:2.0:oob"
SSO_PATH = "/auth/auth/openid_connect"
CONSENT_PATH = "/oauth/authorize"
MAX_STEPS = 10
RENEW_SECONDS = 24 * 3600
STAMP = Path("/opt/data/private/mastodon-login.json")
CSRF = re.compile(r'<meta name="csrf-token" content="([^"]+)"')


def oauth(path: str, body: dict) -> dict:
    status, answer = sso_core.request(api.SERVER + path, body, {"User-Agent": "walle"}, "POST")
    if status != 200 or answer is None:
        raise LoginError(f"{path} HTTP {status}")
    return answer


def code_in(url: str) -> str | None:
    parts = urllib.parse.urlsplit(url)
    if not url.startswith(api.SERVER + "/") or parts.path != CONSENT_PATH + "/native":
        return None
    return urllib.parse.parse_qs(parts.query)["code"][0]


def consent_fields(page, client_id: str) -> dict | None:
    """Returns:
        The hidden fields that approve our own app, None when the page does not ask for it.
    """
    for form in signin.parse_page(page.body).forms:
        fields = {field["name"]: field["value"] for field in form["inputs"] if field["name"]}
        ours = "client_id" in fields and fields["client_id"] == client_id
        if ours and "_method" not in fields and form["action"].endswith(CONSENT_PATH):
            return fields
    return None


def mastodon_step(browser, page, client_id: str, start: str):
    fields = consent_fields(page, client_id)
    if fields:
        return browser.navigate(api.SERVER + CONSENT_PATH, fields)
    token = CSRF.search(page.body)
    if SSO_PATH in page.body and token:
        return browser.navigate(api.SERVER + SSO_PATH, {"authenticity_token": unescape(token.group(1))})
    return browser.navigate(start)


def follow(steps, start: str, find_code, step) -> str:
    """Args:
        steps: the signin.SignIn; it alone fills in the pages of the single sign-on.
        start: the address that asks for the approval.
        find_code: gives the code when an address holds it, else None.
        step: answers a page of the server itself and gives the next one.

    Returns:
        The one-time code.
    """
    page = steps.browser.navigate(start)
    for _ in range(MAX_STEPS):
        code = find_code(page.url)
        if code:
            return code
        if sso_core.https_origin(page.url) == steps.browser.sso:
            page = steps.advance(page, signin.parse_page(page.body))
        else:
            page = step(page)
    raise LoginError("the sign-in did not end after the expected steps")


def authorization_code(browser, credentials, clock, client_id: str) -> str:
    """Args:
        browser: the signin.Browser, pinned to Mastodon and the single sign-on.
        credentials: the account; signin sends them to the single sign-on only.
        clock: the sso_core.Clock.
        client_id: our registered app.

    Returns:
        The one-time code that is exchanged for the key.
    """
    query = {"response_type": "code", "client_id": client_id, "redirect_uri": OUT_OF_BAND, "scope": SCOPES}
    start = f"{api.SERVER}{CONSENT_PATH}?{urllib.parse.urlencode(query)}"
    steps = signin.SignIn(browser, credentials, clock)
    return follow(steps, start, code_in, lambda page: mastodon_step(browser, page, client_id, start))


def stored_key(access) -> dict | None:
    value = access.token(api.KEY_ENTRY)
    return json.loads(value) if value else None


def registration(key: dict) -> dict:
    return {name: key[name] for name in ("client_id", "client_secret")}


def app_of(key: dict | None) -> dict:
    """Returns:
        The app of the stored key, a newly registered one when that app was made for other rights.
    """
    if key and "scopes" in key and key["scopes"] == SCOPES:
        return registration(key)
    body = {"client_name": "Walle scripts", "redirect_uris": OUT_OF_BAND, "scopes": SCOPES}
    return registration(oauth("/api/v1/apps", body))


def revoke(app: dict, token: str) -> None:
    oauth("/oauth/revoke", {**app, "token": token})


def sign_in(access, clock) -> None:
    """Args:
        access: the vault; the new key is stored there before the previous one ends.
        clock: the sso_core.Clock.

    Raises:
        LoginError: the sign-in is refused.
        ApiError: the new key does not work or belongs to another account.
    """
    old = stored_key(access)
    app = app_of(old)
    credentials = access.account(api.SSO_ENTRY)
    browser = signin.Browser(sso_core.make_opener(), api.SERVER, credentials.sso)
    code = authorization_code(browser, credentials, clock, app["client_id"])
    grant = {"grant_type": "authorization_code", "code": code, "redirect_uri": OUT_OF_BAND, "scope": SCOPES}
    token = oauth("/oauth/token", {**app, **grant})["access_token"]
    try:
        api.Client(token, sso_core.make_opener()).require_account()
        access.vault.set_secrets("mastodon-login", {api.KEY_ENTRY: json.dumps({**app, "access_token": token, "scopes": SCOPES})})
    except Exception:
        revoke(app, token)
        raise
    if old:
        revoke(registration(old), old["access_token"])


def may_renew(now: float) -> bool:
    """Returns:
        Whether the last automatic sign-in is a day old. The attempt is noted before it starts,
        so a locked account is not hammered.
    """
    if STAMP.exists() and now - json.loads(STAMP.read_text())["tried"] < RENEW_SECONDS:
        return False
    STAMP.write_text(json.dumps({"tried": now}))
    return True


def connect() -> api.Client:
    """Returns:
        A client whose key was just checked. A refused key is renewed at most once a day.
    """
    access = api.vault_access()
    for _ in range(2):
        key = stored_key(access)
        if key is None:
            raise api.ApiError("no Mastodon key is stored; run mastodon_login.py once")
        client = api.Client(key["access_token"], sso_core.make_opener())
        try:
            client.require_account()
            return client
        except api.Refused:
            if not may_renew(time.time()):
                raise
            sign_in(access, sso_core.Clock(time.time, time.sleep))
    raise api.Refused("the renewed Mastodon key is refused")


def main() -> int:
    try:
        sign_in(api.vault_access(), sso_core.Clock(time.time, time.sleep))
        connect()
    except (LoginError, api.ApiError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"FAIL: unexpected {type(error).__name__}; no detail is printed", file=sys.stderr)
        return 1
    print(f"OK: the new key works and is stored in the vault entry {api.KEY_ENTRY}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
