from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

INVENTED = {
    "GIT_AUTHOR_NAME": "Invented",
    "GIT_AUTHOR_EMAIL": "invented@example.org",
    "GIT_COMMITTER_NAME": "Invented",
    "GIT_COMMITTER_EMAIL": "invented@example.org",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}
SERVICE = b"001e# service=git-upload-pack\n0000"


def environment() -> dict[str, str]:
    """
    Returns:
        What git needs here, without anything that would lead it to a real repository.
    """
    return {name: value for name, value in os.environ.items() if not name.startswith("GIT_")} | INVENTED


def git(folder: Path, *words: str, given: bytes | None = None) -> bytes:
    """Args:
        folder: where git runs.
        words: its arguments.
        given: what it reads.

    Returns:
        What it answers.
    """
    done = subprocess.run(
        ["git", "-C", str(folder), *words], input=given, capture_output=True, check=True, env=environment()
    )
    return done.stdout


class Handler(BaseHTTPRequestHandler):
    server: Server

    def answer(self, code: int, body: bytes = b"") -> None:
        self.send_response(code)
        service = "advertisement" if self.command == "GET" else "result"
        git_asked = "git-upload-pack" in self.path
        self.send_header("Content-Type", f"application/x-git-upload-pack-{service}" if git_asked else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def repository(self, ending: str) -> Path | None:
        folder = self.server.root / urlsplit(self.path).path.removesuffix(ending).strip("/")
        return folder if (folder / "HEAD").is_file() else None

    def do_GET(self) -> None:
        self.server.asked.append((self.path, dict(self.headers)))
        if self.server.locked and self.headers["User-Agent"].startswith("git/"):
            return self.ask_for_a_login()
        return self.look()

    def ask_for_a_login(self) -> None:
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="invented"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def look(self) -> None:
        if self.server.instead is not None:
            self.answer(*self.server.instead)
        elif moved := next((old for old in self.server.moved if self.path.startswith(f"/{old}.git/")), None):
            self.send_response(301)
            self.send_header("Location", self.path.replace(moved, self.server.moved[moved], 1))
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path.startswith("/users/"):
            self.listing()
        elif folder := self.repository("/info/refs"):
            self.answer(200, SERVICE + git(folder, "upload-pack", "--stateless-rpc", "--advertise-refs", "."))
        else:
            self.answer(401)

    def listing(self) -> None:
        address = urlsplit(self.path)
        account = self.server.root / address.path.split("/")[2]
        if not account.is_dir():
            return self.answer(404)
        query = parse_qs(address.query)
        size, page = int(query["per_page"][0]), int(query["page"][0])
        names = sorted(each.name.removesuffix(".git") for each in account.iterdir())
        server = self.server
        found = [{"name": name, "private": name in server.private, "fork": name in server.forks} for name in names]
        return self.answer(200, json.dumps(found[size * (page - 1) : size * page]).encode())

    def do_POST(self) -> None:
        folder = self.repository("/git-upload-pack")
        given = self.rfile.read(int(self.headers["Content-Length"]))
        if folder is None or self.server.instead is not None or self.server.closed:
            return self.answer(503)
        self.server.wanted.append(given)
        return self.answer(200, git(folder, "upload-pack", "--stateless-rpc", ".", given=given))

    def log_message(self, *_args: object) -> None:
        return


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, root: Path):
        super().__init__(("127.0.0.1", 0), Handler)
        self.root = root
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.wanted: list[bytes] = []
        self.instead: tuple[int, bytes] | None = None
        self.closed = self.locked = False
        self.private: set[str] = set()
        self.forks: set[str] = set()
        self.moved: dict[str, str] = {}
        root.mkdir()
        threading.Thread(target=self.serve_forever, args=(0.01,), daemon=True).start()

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    def close(self) -> None:
        self.shutdown()
        self.server_close()


def make(server: Server, name: str) -> Path:
    """Args:
        server: where the repository starts.
        name: account and name of it.

    Returns:
        Its folder, with one commit on the branch main and one tag.
    """
    folder = server.root / f"{name}.git"
    folder.mkdir(parents=True)
    git(folder, "init", "--quiet", "--bare", "--initial-branch=main")
    git(folder, "config", "uploadpack.allowFilter", "true")
    commit(folder, "first")
    git(folder, "tag", "--annotate", "--message=one", "v1", "main")
    return folder


def commit(folder: Path, text: str) -> str:
    """Args:
        folder: a repository.
        text: message of the new commit, and what its only file holds.

    Returns:
        The new commit, the next one of the branch main.
    """
    return commit_on(folder, text, "main", "main")


def commit_on(folder: Path, text: str, branch: str, after: str) -> str:
    """Args:
        folder: a repository.
        text: message of the new commit, and what its only file holds.
        branch: the branch that gets it.
        after: the branch or commit before it; one that does not exist starts a new history.

    Returns:
        The new commit.
    """
    blob = git(folder, "hash-object", "-w", "--stdin", given=text.encode()).decode().strip()
    tree = git(folder, "mktree", given=f"100644 blob {blob}\tfile\n".encode()).decode().strip()
    known = git(folder, "for-each-ref", "--format=%(objectname)", f"refs/heads/{after}").decode().split() or (
        [after] if len(after) == 40 else []
    )
    new = git(folder, "commit-tree", tree, *(word for each in known for word in ("-p", each)), given=text.encode())
    git(folder, "update-ref", f"refs/heads/{branch}", new.decode().strip())
    return new.decode().strip()


def nested(folder: Path, name: str, text: str) -> str:
    """
    Args:
        folder: a repository.
        name: name of a file.
        text: what it holds.

    Returns:
        A commit without another one before it, with this file alone in a folder of its own.
    """
    blob = git(folder, "hash-object", "-w", "--stdin", given=text.encode()).decode().strip()
    inner = git(folder, "mktree", given=f"100644 blob {blob}\t{name}\n".encode()).decode().strip()
    tree = git(folder, "mktree", given=f"040000 tree {inner}\tinner\n".encode()).decode().strip()
    return git(folder, "commit-tree", tree, given=b"x").decode().strip()


def mirror(original: Path, copy: Path) -> None:
    """Args:
        original: a repository.
        copy: where the other server keeps its copy; it gets the state of the original.
    """
    if not copy.exists():
        copy.mkdir(parents=True)
        git(copy, "init", "--quiet", "--bare", "--initial-branch=main")
    git(copy, "fetch", "--quiet", "--prune", str(original), "+refs/*:refs/*")
