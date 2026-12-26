import base64
import importlib
import secrets
import sys
import urllib.parse
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "inner" / "skills" / "walle-matrix-login"
sys.path.insert(0, str(SKILL))

login = importlib.import_module("login")
signin = importlib.import_module("signin")
sso_core = importlib.import_module("sso_core")

HOME = "https://matrix.example.org"
SSO = "https://sso.example.org"
SECRET = b"12345678901234567890"
SEED = base64.b32encode(SECRET).decode()
OTPAUTH = f"otpauth://totp/walle?secret={SEED}&issuer=Keycloak&digits=6&period=30"
FAKE_PASSWORD = secrets.token_hex(8)
CODE_AT_59 = "287082"
FIXED_CLOCK = sso_core.Clock(lambda: 59, lambda seconds: None)
CREDENTIALS = sso_core.Credentials("walle", FAKE_PASSWORD, OTPAUTH, SSO)
LOGIN_FORM = (
    f'<html><head><title>Sign in</title></head><body><form id="kc-form-login" '
    f'action="{SSO}/auth/login-actions/authenticate?session=1&amp;tab=2" method="post">'
    '<input type="hidden" name="credentialId" value="">'
    '<input id="username" name="username" type="text">'
    '<input id="password" name="password" type="password">'
    '<input type="checkbox" name="rememberMe">'
    '<input name="login" type="submit" value="Sign In"></form></body></html>'
)
OTP_FORM = (
    "<html><head><title>Sign in</title></head><body>"
    f'<form id="kc-otp-login-form" action="{SSO}/auth/otp-step" method="post">'
    '<input type="hidden" id="selectedCredentialId" name="selectedCredentialId" value="c1">'
    '<input id="otp" name="otp" autocomplete="off" type="text">'
    '<input name="login" type="submit"></form></body></html>'
)
CONFIRM = (
    "<html><head><title>SSO redirect confirmation</title></head><body>"
    f'<a href="{signin.REDIRECT_URL}?loginToken=syt_fake_login">Continue</a></body></html>'
)


class FakeResponse:
    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self._body = body.encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class BrokenResponse(FakeResponse):
    def __init__(self, error):
        super().__init__(200, {}, "")
        self.error = error

    def read(self):
        raise self.error

    def close(self):
        self.status = None


class FakeOpener:
    def __init__(self, routes):
        self.routes = routes
        self.seen = []

    def open(self, req, timeout):
        data = urllib.parse.parse_qs(req.data.decode(), keep_blank_values=True) if req.data else None
        self.seen.append((req.full_url, data))
        for prefix, answers in self.routes:
            if req.full_url.startswith(prefix):
                return answers.pop(0) if len(answers) > 1 else answers[0]
        raise AssertionError(f"unexpected request {req.full_url}")


def html(body):
    return FakeResponse(200, {}, body)


def redirect(location):
    return FakeResponse(302, {"Location": location}, "")


def with_login_token(token):
    return redirect(f"{signin.REDIRECT_URL}?loginToken={token}")


def sso_routes(otp_answers, callback):
    return [
        (f"{HOME}/_matrix/client/v3/login/sso/redirect", [redirect(f"{SSO}/auth/start")]),
        (f"{SSO}/auth/start", [html(LOGIN_FORM)]),
        (f"{SSO}/auth/login-actions/authenticate", [html(OTP_FORM)]),
        (f"{SSO}/auth/otp-step", otp_answers),
        (f"{HOME}/_synapse/client/oidc/callback", callback),
    ]


def accepting_sso():
    return FakeOpener(sso_routes([with_login_token("t")], []))
