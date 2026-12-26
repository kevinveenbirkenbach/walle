import itertools
import json
import threading
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OWNER, FORK = "owner/walle", "robot/walle"
TODAY = "2026-12-24"
SECONDS = itertools.count(8 * 3600)


def now():
    """Returns:
        A time as GitHub writes it, one second after the last one it gave.
    """
    second = next(SECONDS)
    return f"{TODAY}T{second // 3600:02}:{second // 60 % 60:02}:{second % 60:02}Z"


@dataclass
class Request:
    number: int
    head: str
    branch: str
    title: str
    body: str = ""
    closed: str | None = None
    state: str = "open"
    draft: bool = False
    home: str = FORK
    base: str = "main"
    created: str = f"{TODAY}T08:00:00Z"
    is_gone: bool = False
    merge: str = "0" * 40

    def __setattr__(self, name, value):
        super().__setattr__(name, value)
        if name == "state":
            self.closed = None if value == "open" else now()

    def row(self):
        """Returns:
            It as GitHub lists it.
        """
        return {
            "number": self.number,
            "title": self.title,
            "state": "open" if self.state == "open" else "closed",
            "merged_at": self.closed if self.state == "merged" else None,
            "closed_at": self.closed,
            "merge_commit_sha": self.merge,
            "draft": self.draft,
            "created_at": self.created,
            "user": {"login": self.home.partition("/")[0]} if self.home else None,
            "head": {"sha": self.head, "ref": self.branch, "repo": None if self.is_gone else {"full_name": self.home}},
            "base": {"ref": self.base},
        }


@dataclass
class Hub:
    """Args:
        requests: pull requests of the owner's repository.
        runs: runs of its workflows.
        status: what every question is answered with, 200 when GitHub is well.
        keys: every key somebody showed.
        taken: called with each pull request that somebody opens.
        torn: whether every answer breaks off in the middle.
        fits: called with a pull request, says whether GitHub can merge it, or None while it does not know.
        refused: branches GitHub makes no pull request from, whenever somebody asks.
    """

    requests: list = field(default_factory=list)
    runs: list = field(default_factory=list)
    status: int = 200
    keys: list = field(default_factory=list)
    taken: object = None
    torn: bool = False
    fits: object = None
    refused: tuple = ()

    def listed(self, asked):
        """Args:
            asked: the filters of the question.

        Returns:
            The pull requests of one page, the newest first, and whether there is a next one.
        """
        rows = [each for each in reversed(self.requests) if asked["state"] in ("all", each.state)]
        size, page = int(asked["per_page"]), int(asked["page"])
        return [each.row() for each in rows[(page - 1) * size : page * size]], len(rows) > page * size

    def ran(self, asked):
        """Args:
            asked: the filters of the question.

        Returns:
            The runs for one commit, also those of other branches. One that names no branch belongs to the asked one.
        """
        named = ({"head_branch": asked["branch"]} | run for run in self.runs)
        rows = [run for run in named if run["head_sha"] == asked["head_sha"] and run["event"] == asked["event"]]
        return {"total_count": len(rows), "workflow_runs": rows}

    def run(self, head, path, **other):
        """Args:
            head: commit the run belongs to.
            path: the workflow file.
            other: what is not as usual.
        """
        usual = {
            "head_sha": head,
            "path": path,
            "event": "pull_request",
            "status": "completed",
            "conclusion": "success",
            "run_number": len(self.runs) + 1,
            "repository": {"full_name": OWNER},
            "head_repository": {"full_name": FORK},
        }
        self.runs.append(usual | other)


class Page(BaseHTTPRequestHandler):
    def log_message(self, *_):
        return

    def answer(self, status, said, **more):
        """Args:
            status: status of the answer.
            said: the answer.
            more: further lines of its head.
        """
        body = json.dumps(said).encode()
        self.send_response(status)
        for name, line in more.items():
            self.send_header(name, line)
        if self.server.hub.torn:
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"ff\r\n[")
            return
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def asked(self):
        """Returns:
            Path below the owner's repository and filters of the question; None when GitHub refuses it.
        """
        hub = self.server.hub
        hub.keys.append(self.headers.get("Authorization"))
        if hub.status != 200:
            self.answer(hub.status, {"message": "too many requests"})
            return None
        parts = urllib.parse.urlsplit(self.path)
        return parts.path.removeprefix(f"/repos/{OWNER}"), dict(urllib.parse.parse_qsl(parts.query))

    def do_GET(self):
        asked = self.asked()
        if asked is None:
            return
        path, filters = asked
        if path == "/pulls":
            rows, has_more = self.server.hub.listed(filters)
            self.answer(200, rows, **({"Link": '<http://localhost/next>; rel="next"'} if has_more else {}))
        elif path.startswith("/pulls/"):
            request = next(each for each in self.server.hub.requests if f"/pulls/{each.number}" == path)
            self.answer(200, request.row() | {"mergeable": self.server.hub.fits(request)})
        elif path == "/actions/runs":
            self.answer(200, self.server.hub.ran(filters))
        else:
            self.answer(404, {})

    def do_POST(self):
        asked = self.asked()
        if asked is None:
            return
        given = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        branch = given["head"].partition(":")[2]
        if branch in self.server.hub.refused:
            self.answer(422, {"message": "Validation Failed"})
            return
        number = self.server.hub.taken(branch, given["title"], given["body"])
        self.answer(201, {"number": number})


def serve(hub, port):
    """Args:
        hub: the stand-in.
        port: its port, 0 for any free one.

    Returns:
        The running server.
    """
    server = ThreadingHTTPServer(("127.0.0.1", port), Page)
    server.daemon_threads = True
    server.hub = hub
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    return server
