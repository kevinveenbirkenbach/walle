import base64
import hmac
import http.client
import http.cookiejar
import json
import struct
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

REQUEST_TIMEOUT = 40
TOKEN_KEY = "loginToken"
ENDED = (200, 401)
MATRIX_SESSIONS = "Element, All settings, Sessions"
ALGORITHMS = ("SHA1", "SHA256", "SHA512")
OTPAUTH_DEFAULTS = {"algorithm": "SHA1", "digits": "6", "period": "30"}


class LoginError(Exception):
    def __str__(self):
        """
        Returns:
            The message without control characters; it may quote a server.
        """
        return "".join(
            letter if letter.isprintable() else "?" for letter in super().__str__()
        )


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str
    seed: str | None
    sso: str


@dataclass(frozen=True)
class Clock:
    now: Callable[[], float]
    sleep: Callable[[float], None]


def shown(url):
    return url.split("?")[0]


def https_origin(url):
    """
    Args:
        url: the address to check.

    Returns:
        (host name, port); the port is 443 when the address names none.

    Raises:
        LoginError: the address is no plain https address, carries user
            information or unprintable characters, or names no valid port. The
            message never repeats the address, which may hold a password.
    """
    try:
        parts = urllib.parse.urlsplit(url)
        port = 443 if parts.port is None else parts.port
    except ValueError:
        raise LoginError("refusing an invalid address") from None
    if not url.isprintable():
        raise LoginError("refusing an address with unprintable characters")
    if parts.scheme != "https" or not parts.hostname or not port or "@" in parts.netloc:
        raise LoginError("refusing an address that is no plain https address")
    return parts.hostname, port


def require_origin(url, origins):
    """
    Args:
        url: the address to check.
        origins: the https_origin values that may be contacted.

    Raises:
        LoginError: the address is no plain https address or names another origin.
    """
    host, port = https_origin(url)
    if (host, port) not in origins:
        raise LoginError(f"refusing {host}:{port}: it is not one of the pinned addresses")


def make_opener():
    """
    Returns:
        A urllib opener with a cookie jar that follows no redirect.
    """

    class Hold(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *_args, **_kwargs):
            return None

    return urllib.request.build_opener(
        Hold, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )


def fetch(open_answer, url):
    """
    Args:
        open_answer: callable that sends the request and returns the response.
        url: the address, named in the error without its query.

    Returns:
        (status, response headers, raw body bytes), also for an HTTP error
        status.

    Raises:
        LoginError: the server cannot be reached, a read times out, the
            answer is cut off, or a header holds a forbidden character. The
            message never repeats the header, which may hold a password.
    """
    try:
        try:
            with open_answer() as answer:
                return answer.status, answer.headers, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()
    except urllib.error.URLError as error:
        raise LoginError(f"cannot reach {shown(url)}: {type(error.reason).__name__}") from None
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise LoginError(f"cannot read from {shown(url)}: {type(error).__name__}") from None


def request(url, data=None, headers=None, method=None):
    """
    Args:
        url: https address.
        data: JSON-serialisable body, or bytes for a form body, or None.
        headers: extra request headers.
        method: HTTP method; POST when data is set, else GET.

    Returns:
        (status, the JSON object of the body, None when it holds no object).

    Raises:
        LoginError: the address is no plain https address or cannot be reached.
    """
    https_origin(url)
    body = data
    sent = dict(headers or {})
    if isinstance(data, dict):
        body = json.dumps(data).encode()
        sent["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=sent, method=method)
    status, _headers, raw = fetch(
        lambda: make_opener().open(req, timeout=REQUEST_TIMEOUT), url
    )
    try:
        answer = json.loads(raw)
    except ValueError:
        answer = None
    return status, answer if isinstance(answer, dict) else None


def logout(send, homeserver, token):
    """
    Args:
        send: the request function.
        homeserver: https address of the Matrix server.
        token: the access token to invalidate.

    Returns:
        The HTTP status of the logout call.
    """
    status, _ = send(
        f"{homeserver}/_matrix/client/v3/logout",
        {},
        {"Authorization": f"Bearer {token}"},
    )
    return status


def is_ended(end):
    """
    Args:
        end: callable that ends a granted access and returns the HTTP status.

    Returns:
        True when the server confirmed that the access no longer works, False
        when it answered otherwise or could not be reached.
    """
    try:
        return end() in ENDED
    except LoginError:
        return False


def exchange_login_token(send, homeserver, user, token):
    """
    Args:
        send: the request function.
        homeserver: https address of the Matrix server.
        user: Matrix ID the login must belong to.
        token: the one-time login token of the single sign-on.

    Returns:
        dict with user_id and access_token.

    Raises:
        LoginError: the homeserver refuses the token or it belongs to another account.
    """
    status, answer = send(
        f"{homeserver}/_matrix/client/v3/login",
        {
            "type": "m.login.token",
            "token": token,
            "initial_device_display_name": "walle",
        },
    )
    if status != 200 or not (answer or {}).get("access_token"):
        code = answer["errcode"] if answer and "errcode" in answer else status
        raise LoginError(f"Matrix did not accept the sign-in ({code})")
    if answer.get("user_id") != user:
        mismatch = f"the sign-in belongs to {answer.get('user_id')}, not {user}"
        if not is_ended(lambda: logout(send, homeserver, answer["access_token"])):
            mismatch += f"; its new session is still valid, end it in {MATRIX_SESSIONS}"
        raise LoginError(mismatch)
    return {"user_id": answer["user_id"], "access_token": answer["access_token"]}


def verify_whoami(send, homeserver, user, token):
    """
    Args:
        send: the request function.
        homeserver: https address of the Matrix server.
        user: Matrix ID the token must belong to.
        token: the access token to check.

    Raises:
        LoginError: the token is refused or belongs to another account; the
            caller logs it out.
    """
    status, answer = send(
        f"{homeserver}/_matrix/client/v3/account/whoami",
        headers={"Authorization": f"Bearer {token}"},
    )
    if status != 200 or not answer or not isinstance(answer, dict):
        raise LoginError(f"whoami refused the new token ({status})")
    if answer.get("user_id") != user:
        raise LoginError(f"whoami says {answer.get('user_id')}, not {user}")


@dataclass(frozen=True)
class OtpSpec:
    secret: bytes
    digits: int
    period: int
    algorithm: str


def _base32(raw):
    cleaned = "".join(raw.split()).replace("-", "").upper()
    cleaned += "=" * (-len(cleaned) % 8)
    try:
        return base64.b32decode(cleaned)
    except ValueError:
        raise LoginError(
            "the otp attribute is neither a base32 seed nor an otpauth URI"
        ) from None


def _spec(settings):
    if not settings.get("secret"):
        raise LoginError("the otp attribute holds no secret")
    algorithm = settings["algorithm"].upper()
    if algorithm not in ALGORITHMS:
        raise LoginError(f"the otp attribute names the unsupported algorithm {algorithm}")
    try:
        digits, period = int(settings["digits"]), int(settings["period"])
    except ValueError:
        raise LoginError("the otpauth URI holds a non-numeric digits or period") from None
    return OtpSpec(_base32(settings["secret"]), digits, period, algorithm)


def parse_seed(raw):
    """
    Args:
        raw: a base32 seed or an otpauth://totp/... URI, as KeePassXC stores it.

    Returns:
        The OtpSpec. Parameters the value does not set take the key-URI and
        RFC 6238 defaults: 6 digits, 30 seconds, SHA1.

    Raises:
        LoginError: the value is neither form, holds no secret, or names an
            unsupported algorithm.
    """
    value = raw.strip()
    if value.lower().startswith("otpauth://"):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(value).query)
        given = {name: values[0] for name, values in query.items()}
    else:
        given = {"secret": value}
    return _spec({**OTPAUTH_DEFAULTS, **given})


def totp(spec, at):
    """
    Args:
        spec: the OtpSpec.
        at: unix time in seconds.

    Returns:
        The RFC 6238 code as a zero-padded string of spec.digits digits.
    """
    counter = struct.pack(">Q", int(at // spec.period))
    digest = hmac.new(spec.secret, counter, spec.algorithm.lower()).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**spec.digits).zfill(spec.digits)


def token_in(url):
    tokens = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get(TOKEN_KEY)
    return tokens[0] if tokens else None
