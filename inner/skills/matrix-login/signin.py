import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser

import sso_core

MAX_HOPS = 15
MAX_STEPS = 8
OTP_TRIES = 3
REDIRECTS = (301, 302, 303, 307, 308)
REDIRECT_URL = "https://walle.invalid/matrix-login"
SKIPPED_INPUTS = ("submit", "button", "image", "reset", "file")
TOGGLED_INPUTS = ("checkbox", "radio")
USER_AGENT = "walle-matrix-login"


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms = []
        self.links = []
        self.title = ""
        self._in_title = False

    def _input(self, attributes):
        self.forms[-1]["inputs"].append(
            {
                "name": attributes.get("name") or "",
                "type": (attributes.get("type") or "").lower(),
                "value": attributes.get("value") or "",
                "checked": "checked" in attributes,
            }
        )

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form":
            self.forms.append({"action": attributes.get("action") or "", "inputs": []})
        elif tag == "input" and self.forms:
            self._input(attributes)
        elif tag == "a" and attributes.get("href"):
            self.links.append(attributes["href"])
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data.strip()


def parse_page(html):
    """
    Args:
        html: the page source.

    Returns:
        The PageParser with its forms (action and inputs), links and title.
    """
    parser = PageParser()
    parser.feed(html)
    parser.close()
    return parser


@dataclass
class Page:
    status: int
    url: str
    body: str
    token: str | None


class Browser:
    def __init__(self, opener, homeserver, sso):
        """
        Args:
            opener: an object with open(request, timeout) that follows no
                redirect and keeps cookies, as make_opener builds it.
            homeserver: https address of the Matrix server.
            sso: https address of the single sign-on, the only one that gets
                the credentials; nothing but these two is contacted.

        Raises:
            sso_core.LoginError: one of the two is no plain https address.
        """
        self.opener = opener
        self.sso = sso_core.https_origin(sso)
        self.origins = {sso_core.https_origin(homeserver), self.sso}

    def send(self, url, fields=None):
        sso_core.require_origin(url, self.origins)
        data = urllib.parse.urlencode(fields).encode() if fields is not None else None
        req = urllib.request.Request(
            url, data=data, headers={"User-Agent": USER_AGENT, "Accept": "text/html"}
        )
        status, headers, raw = sso_core.fetch(
            lambda: self.opener.open(req, timeout=sso_core.REQUEST_TIMEOUT), url
        )
        return status, headers.get("Location"), raw.decode("utf-8", "replace")

    def navigate(self, url, fields=None):
        """
        Args:
            url: https address to open; it and every redirect must be pinned.
            fields: form fields to POST, or None for a GET.

        Returns:
            The first Page that is no redirect, or a Page carrying the token
            when a redirect target holds the loginToken (never fetched).

        Raises:
            sso_core.LoginError: too many redirects, or an address that is not pinned.
        """
        for _ in range(MAX_HOPS):
            status, location, body = self.send(url, fields)
            if status not in REDIRECTS or not location:
                return Page(status, url, body, None)
            target = urllib.parse.urljoin(url, location)
            token = sso_core.token_in(target)
            if token:
                return Page(status, target, "", token)
            url, fields = target, None
        raise sso_core.LoginError("the sign-in redirected too often")


def _is_otp(field):
    return field["type"] != "hidden" and field["name"].lower() in ("otp", "totp")


def _is_password(field):
    return field["type"] == "password" and field["name"] == "password"


def _kind(form):
    inputs = form["inputs"]
    if any(_is_otp(field) for field in inputs):
        return "otp"
    if any(_is_password(field) for field in inputs):
        return "login"
    if any(field["name"] == "username" for field in inputs):
        return "username"
    return None


def _value(field, credentials, code):
    if field["name"] == "username":
        return credentials.username
    if _is_otp(field):
        return code
    if _is_password(field):
        return credentials.password
    return field["value"]


def _filled(form, credentials, code):
    fields = {}
    for field in form["inputs"]:
        if not field["name"] or field["type"] in SKIPPED_INPUTS:
            continue
        if field["type"] in TOGGLED_INPUTS and not field["checked"]:
            continue
        fields[field["name"]] = _value(field, credentials, code)
    return fields


def _link_token(page, parsed):
    for href in parsed.links:
        token = sso_core.token_in(urllib.parse.urljoin(page.url, href))
        if token:
            return token
    return None


class SignIn:
    def __init__(self, browser, credentials, clock):
        """
        Args:
            browser: the Browser.
            credentials: the single sign-on sso_core.Credentials.
            clock: the sso_core.Clock.
        """
        self.browser = browser
        self.credentials = credentials
        self.clock = clock
        self.spec = sso_core.parse_seed(credentials.seed) if credentials.seed else None
        self.sent = {"username": 0, "login": 0, "otp": 0}

    def _otp_code(self):
        if self.spec is None:
            raise sso_core.LoginError(
                "the sign-in asks for a one-time code but the entry has no otp attribute"
            )
        if self.sent["otp"] >= OTP_TRIES:
            raise sso_core.LoginError(f"the one-time code was refused {OTP_TRIES} times")
        if self.sent["otp"]:
            now = self.clock.now()
            self.clock.sleep(self.spec.period - now % self.spec.period + 1)
        return sso_core.totp(self.spec, self.clock.now())

    def _code(self, kind):
        if kind == "otp":
            return self._otp_code()
        if self.sent[kind]:
            raise sso_core.LoginError("the single sign-on refused the user name or password")
        return ""

    def advance(self, page, parsed):
        """
        Args:
            page: the current sign-in Page.
            parsed: its parse_page result.

        Returns:
            The Page after submitting the form the page asks for.

        Raises:
            sso_core.LoginError: the page asks for nothing known, another
                server than the single sign-on delivers the form or receives
                it, or a step is refused.
        """
        form = next((f for f in parsed.forms if _kind(f)), None)
        if form is None:
            raise sso_core.LoginError(
                f"unexpected page in the sign-in (HTTP {page.status}, title '{parsed.title}')"
            )
        action = urllib.parse.urljoin(page.url, form["action"])
        for address in (page.url, action):
            sso_core.require_origin(address, {self.browser.sso})
        kind = _kind(form)
        code = self._code(kind)
        self.sent[kind] += 1
        return self.browser.navigate(action, _filled(form, self.credentials, code))


def headless_login_token(browser, homeserver, credentials, clock):
    """
    Args:
        browser: the Browser.
        homeserver: https address of the Matrix server.
        credentials: the single sign-on sso_core.Credentials; seed is the otp
            attribute (base32 or otpauth URI) or None.
        clock: the sso_core.Clock.

    Returns:
        The loginToken the homeserver issues after the sign-in.

    Raises:
        sso_core.LoginError: a page that is neither a sign-in step nor the end, a
            refused password, or a refused one-time code.
    """
    start = f"{homeserver}/_matrix/client/v3/login/sso/redirect?" + urllib.parse.urlencode(
        {"redirectUrl": REDIRECT_URL}
    )
    page = browser.navigate(start)
    signin = SignIn(browser, credentials, clock)
    for _ in range(MAX_STEPS):
        parsed = parse_page(page.body)
        token = page.token or _link_token(page, parsed)
        if token:
            return token
        page = signin.advance(page, parsed)
    raise sso_core.LoginError("the sign-in did not end after the expected steps")
