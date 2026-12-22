import base64
import http.client
import ssl
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from . import Away, DailyError

TIMEOUT = 8
MAX_BYTES = 8 * 1024 * 1024
MULTISTATUS = 207
GONE = (404, 410)
CHANGED = 412
BUSY = (408, 425)
THROTTLED = 429
NO_LOGIN = 401
FORBIDDEN = 403
ADDRESS = "/:?#[]@!$&'()*+,;=%"
UNREADABLE = (400, 413, 415, 422)
DAV = "{DAV:}"
CAL = "{urn:ietf:params:xml:ns:caldav}"
QUERY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    "<D:prop><D:getetag/><C:calendar-data>{expand}</C:calendar-data></D:prop>"
    '<C:filter><C:comp-filter name="VCALENDAR"><C:comp-filter name="{kind}">{span}</C:comp-filter></C:comp-filter></C:filter>'
    "</C:calendar-query>"
)


@dataclass(frozen=True)
class Entry:
    href: str
    etag: str
    data: str


class Refused(DailyError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Unreadable(Refused):
    pass


class Throttled(Away):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # Exception: urllib sends the password along to whatever host a redirect names.
    def redirect_request(self, *_args):
        return None


class Cloud:
    def __init__(self, account, dav_path):
        parts = urllib.parse.urlsplit(account.url)
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.user = urllib.parse.quote(account.user, safe="")
        self.home = parts.path + dav_path.replace("{user}", self.user)
        login = f"{account.user}:{account.password}".encode()
        self.headers = {"Authorization": "Basic " + base64.b64encode(login).decode(), "User-Agent": "walle-daily-life"}
        self.opener = urllib.request.build_opener(NoRedirect)
        self.silent = None

    def folder(self, name):
        return f"{self.home}{urllib.parse.quote(name, safe='')}/"

    def send(self, method, href, body=None, headers=None):
        """
        Args:
            method: HTTP method.
            href: path on the cloud, with or without its address in front.
            body: text to send.
            headers: further headers.

        Returns:
            Status, ETag and text of the answer; a 404, 410 or 412 is an answer too.

        Raises:
            Away: no usable answer came; every later request of this command then fails at once.
            Refused: the cloud answered and will not do it.
        """
        if self.silent:
            raise self.silent
        try:
            return self.exchange(method, href, body, headers)
        except Away as error:
            self.silent = error
            raise

    def exchange(self, method, href, body, headers):
        href = href.removeprefix(self.origin)
        if not href.startswith("/") or href.startswith("//"):
            raise Refused(0, "The cloud names an entry outside of itself.")
        data = None if body is None else body.encode()
        request = urllib.request.Request(self.origin + href, data=data, method=method, headers={**self.headers, **(headers or {})})
        try:
            with self.opener.open(request, timeout=TIMEOUT) as response:
                return response.status, response.headers.get("ETag") or "", response.read(MAX_BYTES).decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            with error:
                return self.judge(error.code)
        except urllib.error.URLError as error:
            if isinstance(error.reason, ssl.SSLCertVerificationError):
                raise Refused(0, "The certificate of the cloud is not trusted.") from error
            raise Away("The cloud does not answer.") from error
        except (OSError, http.client.HTTPException) as error:
            raise Away("The cloud does not answer.") from error

    @staticmethod
    def judge(status):
        if status in (*GONE, CHANGED):
            return status, "", ""
        if status == THROTTLED:
            raise Throttled("The cloud wants walle to slow down.")
        if status >= 500 or status in BUSY:
            raise Away("The cloud does not answer.")
        if status == NO_LOGIN:
            raise Refused(status, "The cloud refuses the login of walle.")
        if status == FORBIDDEN:
            raise Refused(status, "The cloud does not allow this to walle.")
        raise Refused(status, f"The cloud refuses this with status {status}.")

    def query(self, name, kind, span=None):
        """
        Args:
            name: calendar or task list, as it stands in its address.
            kind: VEVENT or VTODO.
            span: start and end in UTC as iCalendar texts; repeated events come back one by one.

        Returns:
            A list of Entry.

        Raises:
            Away: no usable answer came.
            Refused: the calendar does not exist or is closed for walle.
        """
        limits = 'start="{}" end="{}"/>'.format(*span) if span else ""
        body = QUERY.format(
            kind=kind,
            expand=f"<C:expand {limits}" if span else "",
            span=f"<C:time-range {limits}" if span else "",
        )
        headers = {"Depth": "1", "Content-Type": "application/xml; charset=utf-8"}
        status, _etag, text = self.send("REPORT", self.folder(name), body, headers)
        if status in GONE:
            raise Refused(status, f"The cloud has no calendar or list named {name} for walle.")
        if status != MULTISTATUS:
            raise Away("The cloud does not answer properly.")
        entries = self.entries(text)
        if not all(self.inside(self.folder(name), entry.href) for entry in entries):
            raise Refused(0, f"The cloud names an entry outside of {name}.")
        return entries

    def entries(self, text):
        try:
            root = ET.fromstring(text)
        except ET.ParseError as error:
            raise Away("The cloud does not answer properly.") from error
        return [entry for entry in map(self.entry, root.iter(f"{DAV}response")) if entry.data]

    def inside(self, folder, href):
        """
        Args:
            folder: path of a calendar or list.
            href: address of an entry, as the cloud names it.

        Returns:
            True when the entry lies in that folder and in no other.
        """
        # Exception: walle may write in several lists, and an answer that names another one would change that.
        home, path = urllib.parse.unquote(folder), urllib.parse.unquote(href.removeprefix(self.origin))
        name = path.removeprefix(home)
        return path.startswith(home) and name not in ("", ".", "..") and not set(name) & set("/?#\\")

    @staticmethod
    def entry(response):
        return Entry(
            href=urllib.parse.quote(response.findtext(f"{DAV}href", "").strip(), safe=ADDRESS),
            etag=response.findtext(f".//{DAV}getetag", "").strip(),
            data=response.findtext(f".//{CAL}calendar-data", ""),
        )

    def get(self, href):
        status, etag, text = self.send("GET", href)
        if status in GONE:
            return None
        if not etag:
            raise Refused(status, "The cloud gives its entries no version, so a change could overwrite a newer one.")
        return Entry(href, etag, text)

    def create(self, href, data):
        """
        Args:
            href: path of the new entry.
            data: its text.

        Returns:
            True; the entry is there now.

        Raises:
            Away: no usable answer came.
            Unreadable: the cloud does not take this text.
            Refused: the calendar does not exist or takes nothing from walle.
        """
        # Exception: an entry that is there already is the one an earlier try sent before its answer got lost.
        status = self.put(href, data, {"If-None-Match": "*"})
        if status in GONE or (status == CHANGED and self.get(href) is None):
            raise Refused(status, "The cloud has no such list for walle, or takes no new entry.")
        return True

    def replace(self, href, data, etag):
        return self.put(href, data, {"If-Match": etag}) not in (*GONE, CHANGED)

    def put(self, href, data, condition):
        try:
            status, _etag, _text = self.send("PUT", href, data, {"Content-Type": "text/calendar; charset=utf-8", **condition})
        except Refused as error:
            if error.status in UNREADABLE:
                raise Unreadable(error.status, str(error)) from error
            raise
        return status

    def delete(self, href, etag):
        status, _etag, _text = self.send("DELETE", href, headers={"If-Match": etag})
        return status != CHANGED
