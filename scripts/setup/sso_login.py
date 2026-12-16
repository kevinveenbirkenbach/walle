import argparse
import base64
import http.server
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

WAIT_SECONDS = 600
POLL_SECONDS = 2


class LoginError(Exception):
    pass


def request(url, data=None, headers=None, method=None):
    """
    Args:
        url: https address.
        data: JSON-serialisable body, or bytes for a form body, or None.
        headers: extra request headers.
        method: HTTP method; POST when data is set, else GET.

    Returns:
        (status, parsed JSON body or None).

    Raises:
        LoginError: the address is no https address or cannot be reached.
    """
    if not url.startswith("https://"):
        raise LoginError(f"refusing {url.split('?')[0]}: only https addresses are used")
    body = data
    sent = dict(headers or {})
    if isinstance(data, dict):
        body = json.dumps(data).encode()
        sent["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=sent, method=method)
    try:
        with urllib.request.urlopen(req, timeout=40) as answer:
            status, raw = answer.status, answer.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    except urllib.error.URLError as error:
        raise LoginError(
            f"could not reach {url.split('?')[0]}: {error.reason}"
        ) from None
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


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
        f"Sign in there as {account}, not as yourself, with the password and the code from the authenticator app.",
        "The wizard waits up to 10 minutes.",
    )


class TokenCatcher(http.server.BaseHTTPRequestHandler):
    token = None

    def do_GET(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        tokens = query.get("loginToken")
        TokenCatcher.token = tokens[0] if tokens else None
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
    back = f"http://127.0.0.1:{server.server_address[1]}/"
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
    status, answer = request(
        f"{homeserver}/_matrix/client/v3/login",
        {
            "type": "m.login.token",
            "token": TokenCatcher.token,
            "initial_device_display_name": "walle",
        },
    )
    if status != 200 or not (answer or {}).get("access_token"):
        code = answer["errcode"] if answer and "errcode" in answer else status
        raise LoginError(f"Matrix did not accept the sign-in ({code})")
    if answer.get("user_id") != user:
        request(
            f"{homeserver}/_matrix/client/v3/logout",
            {},
            {"Authorization": f"Bearer {answer['access_token']}"},
        )
        raise LoginError(
            f"the browser signed in as {answer.get('user_id')}, not {user}; "
            "use a private window and sign in as the agent"
        )
    return {"user_id": answer["user_id"], "access_token": answer["access_token"]}


def revoke_app_password(nextcloud, login, password):
    pair = base64.b64encode(f"{login}:{password}".encode()).decode()
    request(
        f"{nextcloud}/ocs/v2.php/core/apppassword",
        headers={"Authorization": f"Basic {pair}", "OCS-APIRequest": "true"},
        method="DELETE",
    )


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
    open_in_private_window(flow["login"], account)
    poll = urllib.parse.urlencode({"token": flow["poll"]["token"]}).encode()
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        status, grant = request(flow["poll"]["endpoint"], poll)
        if status == 200 and grant:
            break
        time.sleep(POLL_SECONDS)
    else:
        raise LoginError("no Nextcloud grant arrived within 10 minutes")
    if grant["loginName"] != account:
        revoke_app_password(nextcloud, grant["loginName"], grant["appPassword"])
        raise LoginError(
            f"the browser granted access for {grant['loginName']}, not {account}; "
            "use a private window and sign in as the agent"
        )
    return {"login_name": grant["loginName"], "app_password": grant["appPassword"]}


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="service", required=True)
    matrix = sub.add_parser("matrix")
    matrix.add_argument("--homeserver", required=True)
    matrix.add_argument("--user", required=True)
    cloud = sub.add_parser("nextcloud")
    cloud.add_argument("--url", required=True)
    cloud.add_argument("--account", required=True)
    args = parser.parse_args(argv)
    try:
        if args.service == "matrix":
            result = matrix_login(args.homeserver, args.user)
        else:
            result = nextcloud_login(args.url, args.account)
    except LoginError as error:
        tell(f"FAIL: {error}")
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
