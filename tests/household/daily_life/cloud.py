import hashlib
import json
import posixpath
import re
import secrets
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from xml.sax.saxutils import escape

DAV_PATH = "/dav/{user}/"
USER = "robot"
PASSWORD = secrets.token_urlsafe()
CONFIG = """
state_dir = "{state}"
timezone = "Europe/Berlin"
dav_path = "{dav}"
task_list = "shopping"
shared_calendars = ["household"]
birthday_calendar = "birthdays"
bin_calendar = "bins"
tell = ["{tell}"]
household = "matrix:!all:example.org"
titles_for_model = "yes"
[weather]
url = "{url}/forecast"
latitude = 52.5163
longitude = 13.3777
[people.nick]
chat = "matrix:!nick:example.org"
calendars = ["nick-own"]
"""


TELL = """#!/usr/bin/env python3
import json, sys, time
from pathlib import Path
here = Path(sys.argv[0]).parent
if (here / "slow").exists():
    time.sleep(3)
if (here / "silent").exists():
    sys.exit(1)
with open(here / "sent", "a", encoding="utf-8") as sent:
    print(json.dumps([sys.argv[1:], sys.stdin.read()]), file=sent)
if (here / "garbled").exists():
    sys.stdout.buffer.write(bytes([255]))
"""


def new_chat(folder):
    """
    Args:
        folder: folder for the stand-in of the program that writes into a chat; a file named silent makes it fail, one named slow wait, one named garbled answer with a byte that is no text.

    Returns:
        Path of the program.
    """
    program = Path(folder) / "tell"
    program.write_text(TELL, encoding="utf-8")
    program.chmod(0o755)
    return program


def sent(folder):
    """
    Args:
        folder: the folder of new_chat.

    Returns:
        Pairs of the words behind the program and the text, one per message.
    """
    kept = Path(folder) / "sent"
    return [tuple(json.loads(line)) for line in kept.read_text(encoding="utf-8").splitlines()] if kept.exists() else []


class FakeCloud:
    def __init__(self):
        self.files = {}
        self.away = False
        self.lose_answer_of = None
        self.lose_question_of = None
        self.refuse = {}
        self.lies = {}
        self.forecasts = []
        self.forecast = None
        self.paths = []
        self.lock = threading.Lock()

    @staticmethod
    def etag(data):
        return f'"{hashlib.sha256(data.encode()).hexdigest()[:12]}"'

    def titles(self):
        found = [re.search(r"SUMMARY:(.*?)\r?\n", data)[1] for path, data in self.files.items() if "/shopping/" in path]
        return sorted(found)

    def put(self, folder, name, data):
        self.files[f"{DAV_PATH.format(user=USER)}{folder}/{name}.ics"] = data

    def task(self, name, title, *extra):
        lines = ["BEGIN:VCALENDAR", "BEGIN:VTODO", f"UID:{name}", f"SUMMARY:{title}", *extra, "END:VTODO", "END:VCALENDAR", ""]
        self.put("shopping", name, "\r\n".join(lines))

    def event(self, folder, name, *lines):
        self.put(folder, name, "\r\n".join(["BEGIN:VCALENDAR", "BEGIN:VEVENT", f"UID:{name}", *lines, "END:VEVENT", "END:VCALENDAR", ""]))

    def multistatus(self, folder):
        shown = {**{path: path for path in self.files}, **self.lies}
        responses = "".join(
            f"<D:response><D:href>{shown[path]}</D:href><D:propstat><D:prop><D:getetag>{escape(self.etag(data))}</D:getetag>"
            f"<C:calendar-data>{escape(data)}</C:calendar-data></D:prop></D:propstat></D:response>"
            for path, data in self.files.items()
            if path.startswith(folder)
        )
        return f'<D:multistatus xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">{responses}</D:multistatus>'

    def change(self, method, path, data, headers):
        match, none_match = headers.get("If-Match"), headers.get("If-None-Match")
        with self.lock:
            current = self.files.get(path)
            if method == "DELETE" and current is None:
                return 404
            if (none_match and current is not None) or (match and (current is None or self.etag(current) != match)):
                return 412
            if method == "DELETE":
                del self.files[path]
                return 204
            self.files[path] = data
            return 201 if current is None else 204


class Handler(BaseHTTPRequestHandler):
    cloud = None

    def log_message(self, *_args):
        return None

    def answer(self, status, text="", etag=None):
        self.send_response(status)
        if etag:
            self.send_header("ETag", etag)
        if status == 302:
            self.send_header("Location", f"{self.cloud.url}/elsewhere")
        body = text.encode()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_all(self):
        data = self.rfile.read(int(self.headers["Content-Length"]) if "Content-Length" in self.headers else 0).decode()
        url = urlsplit(self.path)
        if url.path == "/forecast":
            self.cloud.forecasts.append(parse_qs(url.query))
            return self.answer(200 if self.cloud.forecast else 503, json.dumps(self.cloud.forecast))
        if self.cloud.away:
            return self.connection.close()
        self.cloud.paths.append(url.path)
        if self.command in self.cloud.refuse:
            return self.answer(self.cloud.refuse[self.command])
        path = posixpath.normpath(unquote(url.path))
        if self.command == "REPORT":
            return self.answer(207, self.cloud.multistatus(url.path))
        if self.command == "GET":
            found = self.cloud.files.get(path)
            return self.answer(404) if found is None else self.answer(200, found, self.cloud.etag(found))
        return self.change(path, data)

    def change(self, path, data):
        if self.cloud.lose_question_of == self.command:
            self.cloud.lose_question_of, self.cloud.away = None, True
            return self.connection.close()
        status = self.cloud.change(self.command, path, data, self.headers)
        if self.cloud.lose_answer_of == self.command:
            self.cloud.lose_answer_of, self.cloud.away = None, True
            return self.connection.close()
        return self.answer(status)

    do_GET = do_PUT = do_DELETE = do_REPORT = handle_all


@contextmanager
def running(folder):
    cloud = FakeCloud()
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("CloudHandler", (Handler,), {"cloud": cloud}))
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    cloud.url = f"http://127.0.0.1:{server.server_port}"
    cloud.config = Path(folder) / "config.toml"
    cloud.config.write_text(CONFIG.format(state=Path(folder) / "state", dav=DAV_PATH, url=cloud.url, tell=new_chat(folder)), encoding="utf-8")
    try:
        yield cloud
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
