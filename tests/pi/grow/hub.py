import json
import threading
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OWNER, FORK = "owner/walle", "robot/walle"
TODAY = "2026-12-24"


@dataclass
class Request:
    number: int
    head: str
    branch: str
    title: str
    body: str = ""
    state: str = "open"
    draft: bool = False
    home: str = FORK
    base: str = "main"
    created: str = f"{TODAY}T08:00:00Z"

    def row(self):
        """Returns:
            It as GitHub lists it.
        """
        return {
            "number": self.number,
            "title": self.title,
            "state": "open" if self.state == "open" else "closed",
            "merged_at": f"{TODAY}T09:00:00Z" if self.state == "merged" else None,
            "draft": self.draft,
            "created_at": self.created,
            "head": {"sha": self.head, "ref": self.branch, "repo": {"full_name": self.home}},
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
        refused: branches GitHub makes no pull request from, whenever somebody asks.
    """

    requests: list = field(default_factory=list)
    runs: list = field(default_factory=list)
    status: int = 200
    keys: list = field(default_factory=list)
    taken: object = None
    torn: bool = False
    refused: tuple = ()

    def listed(self, asked):
        """Args:
            asked: the filters of the question.

        Returns:
            The pull requests of one page, the newest first.
        """
        rows = [
            each
            for each in reversed(self.requests)
            if asked["state"] == "all" or asked["state"] == each.state
            and all(asked[name] == value for name, value in self.names(each).items() if name in asked)
        ]
        size, page = int(asked["per_page"]), int(asked["page"])
        return [each.row() for each in rows[(page - 1) * size : page * size]]

    def names(self, each):
        """Args:
            each: a pull request.

        Returns:
            What a question may filter it by.
        """
        return {"base": each.base, "head": f"{each.home.partition('/')[0]}:{each.branch}"}

    def ran(self, asked):
        """Args:
            asked: the filters of the question.

        Returns:
            The runs for one commit.
        """
        rows = [run for run in self.runs if run["head_sha"] == asked["head_sha"] and run["event"] == asked["event"]]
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
        }
        self.runs.append(usual | other)


class Page(BaseHTTPRequestHandler):
    def log_message(self, *_):
        return

    def answer(self, status, said):
        """Args:
            status: status of the answer.
            said: the answer.
        """
        body = json.dumps(said).encode()
        self.send_response(status)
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
            self.answer(200, self.server.hub.listed(filters))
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
