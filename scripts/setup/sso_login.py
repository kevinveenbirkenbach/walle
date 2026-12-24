import argparse
import base64
import http.server
import importlib
import json
import secrets
import sys
import time
import urllib.parse
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2] / "inner" / "skills" / "walle-matrix-login"
sys.path.insert(0, str(SKILL_DIR))

sso_core = importlib.import_module("sso_core")
LoginError = sso_core.LoginError
request = sso_core.request

WAIT_SECONDS = 600
POLL_SECONDS = 2
CLOUD_PASSWORDS = "Nextcloud, Settings, Security"


def tell(*lines):
    print(*lines, sep="\n", file=sys.stderr, flush=True)


def open_in_private_window(url, account):
    tell(
        "",
        "Open a PRIVATE browser window (Ctrl+Shift+N in Chrome, Ctrl+Shift+P in Firefox),",
        "copy the link below into it and press Enter:",
        "",
        f"  {url}",
        "",
        f"Sign in there as {account} (never as yourself) with the password and the code of the authenticator app.",
        "The wizard waits up to 10 minutes.",
    )


class TokenCatcher(http.server.BaseHTTPRequestHandler):
    timeout = POLL_SECONDS
    token = None

    def do_GET(self):
        way = self.path.partition("?")[0]
        if not secrets.compare_digest(way.encode(), self.server.way.encode()):
            self.send_error(404)
            return
        TokenCatcher.token = sso_core.token_in(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            b"Done. You can close this window and go back to the wizard.\n"
        )

    def log_message(self, *_args):
        return


def catch_login_token():
    server = http.server.HTTPServer(("127.0.0.1", 0), TokenCatcher)
    server.timeout = POLL_SECONDS
    server.way = f"/{secrets.token_urlsafe()}"
    return server


def matrix_login(homeserver, user):
    """
    Args:
        homeserver: https address of the Matrix server.
        user: Matrix ID the browser login must belong to.

    Returns:
        dict with user_id and access_token.

    Raises:
        LoginError: no login within the wait time, or the wrong account.
    """
    server = catch_login_token()
    back = f"http://127.0.0.1:{server.server_address[1]}{server.way}"
    url = (
        f"{homeserver}/_matrix/client/v3/login/sso/redirect?"
        + urllib.parse.urlencode({"redirectUrl": back})
    )
    open_in_private_window(url, user)
    deadline = time.monotonic() + WAIT_SECONDS
    with server:
        while TokenCatcher.token is None and time.monotonic() < deadline:
            server.handle_request()
    if TokenCatcher.token is None:
        raise LoginError("no Matrix sign-in arrived within 10 minutes")
    return sso_core.exchange_login_token(request, homeserver, user, TokenCatcher.token)


def revoke_app_password(nextcloud, login, password):
    """
    Args:
        nextcloud: https address of the Nextcloud.
        login: user name the app password belongs to.
        password: the app password to delete.

    Returns:
        The HTTP status of the delete call.
    """
    pair = base64.b64encode(f"{login}:{password}".encode()).decode()
    status, _ = request(
        f"{nextcloud}/ocs/v2.php/core/apppassword",
        headers={"Authorization": f"Basic {pair}", "OCS-APIRequest": "true"},
        method="DELETE",
    )
    return status


def revoke(homeserver, nextcloud, account, token, app_password):
    """
    Args:
        homeserver: https address of the Matrix server.
        nextcloud: https address of the Nextcloud.
        account: user name the app password belongs to.
        token: the Matrix access token, empty when none was granted.
        app_password: the Nextcloud app password, empty when none was granted.

    Returns:
        What is still valid and where the operator ends it, one text each.
    """
    grants = (
        (
            token,
            f"the new Matrix session ({sso_core.MATRIX_SESSIONS})",
            lambda: sso_core.logout(request, homeserver, token),
        ),
        (
            app_password,
            f"the new app password ({CLOUD_PASSWORDS})",
            lambda: revoke_app_password(nextcloud, account, app_password),
        ),
    )
    left = []
    for secret, name, end in grants:
        if not secret:
            continue
        if not sso_core.is_ended(end):
            left.append(name)
    return left


def texts_in(answer, *paths):
    """
    Args:
        answer: what the Nextcloud answered.
        paths: the keys that lead to each wanted text.

    Returns:
        The texts, in the order of the paths.

    Raises:
        LoginError: one of them is missing or no plain text.
    """
    found = []
    for path in paths:
        value = answer
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        if not isinstance(value, str) or not value.isprintable():
            raise LoginError(
                f"the answer of the Nextcloud holds no {' '.join(path)}; check its address"
            )
        found.append(value)
    return found


def nextcloud_login(nextcloud, account):
    """
    Args:
        nextcloud: https address of the Nextcloud.
        account: user name the browser login must belong to.

    Returns:
        dict with login_name and app_password.

    Raises:
        LoginError: no grant within the wait time, or the wrong account.
    """
    status, flow = request(f"{nextcloud}/index.php/login/v2", b"")
    if status != 200 or not flow:
        raise LoginError(f"Nextcloud did not start a login ({status})")
    page, endpoint, ticket = texts_in(
        flow, ("login",), ("poll", "endpoint"), ("poll", "token")
    )
    for address in (page, endpoint):
        sso_core.require_origin(address, {sso_core.https_origin(nextcloud)})
    open_in_private_window(page, account)
    poll = urllib.parse.urlencode({"token": ticket}).encode()
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        status, grant = request(endpoint, poll)
        if status == 200 and grant:
            break
        time.sleep(POLL_SECONDS)
    else:
        raise LoginError("no Nextcloud grant arrived within 10 minutes")
    login, app_password = texts_in(grant, ("loginName",), ("appPassword",))
    if login != account:
        mismatch = (
            f"the browser granted access for {login}, not {account}; "
            "use a private window and sign in as the agent"
        )
        if not sso_core.is_ended(
            lambda: revoke_app_password(nextcloud, login, app_password)
        ):
            mismatch += f"; the new app password is still valid, end it in {CLOUD_PASSWORDS}"
        raise LoginError(mismatch)
    return {"login_name": login, "app_password": app_password}


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="service", required=True)
    matrix = sub.add_parser("matrix")
    matrix.add_argument("--homeserver", required=True)
    matrix.add_argument("--user", required=True)
    cloud = sub.add_parser("nextcloud")
    cloud.add_argument("--url", required=True)
    cloud.add_argument("--account", required=True)
    undo = sub.add_parser("revoke")
    undo.add_argument("--homeserver", required=True)
    undo.add_argument("--url", required=True)
    undo.add_argument("--account", required=True)
    args = parser.parse_args(argv)
    if args.service == "revoke":
        token, app_password = sys.stdin.read().split("\n")[:2]
        left = revoke(args.homeserver, args.url, args.account, token, app_password)
        tell(
            f"WARN: still valid, end it yourself: {'; '.join(left)}"
            if left
            else "The accesses granted in this run are revoked again."
        )
        return int(bool(left))
    try:
        if args.service == "matrix":
            result = matrix_login(args.homeserver, args.user)
        else:
            result = nextcloud_login(args.url, args.account)
    except LoginError as error:
        tell(f"FAIL: {error}")
        return 1
    except KeyboardInterrupt:
        tell("FAIL: you stopped the sign-in")
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
