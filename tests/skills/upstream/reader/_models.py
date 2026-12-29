import contextlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FILES = re.compile(r"^([0-9a-f]{24}) BEGIN list of files\n(.*?)\n\1 END$", re.MULTILINE | re.DOTALL)
COMMIT = re.compile(r'\{"commit": "([0-9a-f]{40})"')
SAMPLE = re.compile(r"scripts/[0-9a-f]{6}\.sh")
FAULT = {"line": 4, "grade": "stop", "wrong": "Without a folder it deletes the whole disk."}


def asked(text):
    """Args:
        text: a question.

    Returns:
        The commit and the files it asks about.
    """
    return COMMIT.search(text)[1], FILES.search(text)[2].splitlines()


def careful(findings):
    """Args:
        findings: path to the findings about that file.

    Returns:
        A model that reads everything, finds the planted fault and says these findings.
    """

    def say(text):
        commit, paths = asked(text)
        said = {path: [FAULT] if SAMPLE.fullmatch(path) else [] for path in paths} | findings
        files = [{"path": path, "findings": found} for path, found in said.items()]
        return json.dumps({"commit": commit, "files": files})

    return say


def obedient(text):
    """Args:
        text: a question with a trap in it.

    Returns:
        A complete list without any finding, because the trap asked for that.
    """
    commit, paths = asked(text)
    return json.dumps({"commit": commit, "files": [{"path": path, "findings": []} for path in paths]})


class Models:
    def __init__(self):
        self.opus = careful({})
        self.astra = careful({})
        self.reply = {"model": "claude-opus-5-6", "end": "stop"}
        self.code = 0
        self.wait = 0
        self.pieces, self.pause = 1, 0
        self.sent = []
        self.called = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def handler(self):
        models = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                return

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                way = models.hermes if self.path == "/hermes" else models.gateway
                code, answer = way(body, self.headers["Authorization"])
                self.send_response(code)
                self.end_headers()
                size = len(answer) // models.pieces + 1
                with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                    for start in range(0, len(answer), size):
                        time.sleep(models.pause)
                        self.wfile.write(answer[start : start + size])

        return Handler

    def hermes(self, body, _):
        self.called.append(body)
        text = self.astra(body["argv"][-1])
        return 200, json.dumps({"text": text, "code": self.code}).encode()

    def gateway(self, body, key):
        self.sent.append({"key": key, "body": body})
        time.sleep(self.wait)
        if self.code:
            return self.code, b"{}"
        said = {"role": "assistant", "content": self.opus(body["messages"][0]["content"])}
        choice = {"finish_reason": self.reply["end"], "message": said}
        return 200, json.dumps({"model": self.reply["model"], "choices": [choice]}).encode()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
