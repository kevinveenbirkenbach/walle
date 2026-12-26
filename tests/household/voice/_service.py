import io
import json
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import StreamRequestHandler, ThreadingUnixStreamServer


def tone(seconds):
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\x00\x10" * int(16000 * seconds))
    return file.getvalue()


class Served:
    def serve(self, server):
        self.hold = threading.Event()
        self.hold.set()
        self.seen = []
        self.server = server
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self.hold.set()
        self.server.shutdown()
        self.server.server_close()


class House(Served):
    def __init__(self, path):
        self.path = str(path)
        self.answer = b'{"done": true}\n'
        self.came = lambda: None
        self.serve(ThreadingUnixStreamServer(self.path, self._handler()))

    def _handler(self):
        house = self

        class Handler(StreamRequestHandler):
            def handle(self):
                line = self.rfile.read()
                house.came()
                house.seen.append(json.loads(line))
                house.hold.wait(5)
                try:
                    self.wfile.write(house.answer)
                except BrokenPipeError:
                    return

        return Handler


class StandIn(Served):
    def __init__(self):
        self.text = "Hey Walle, was gibt es heute zu essen?"
        self.language = "german"
        self.answer = "Es gibt Suppe."
        self.api_base = "http://speech:8080/v1"
        self.fallbacks = []
        self.broken = set()
        self.redirect = ""
        self.spoken_seconds = 0.2
        self.status = "completed"
        self.toolsets = [
            {"name": "web", "enabled": True, "tools": ["web_search", "web_extract"]},
            {"name": "terminal", "enabled": False, "tools": ["terminal"]},
        ]
        self.held = "/v1/responses"
        self.serve(ThreadingHTTPServer(("127.0.0.1", 0), self._handler()))
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def asked(self, path):
        return [body for seen, body in self.seen if seen == path]

    def reply(self, path):
        if path == self.held:
            self.hold.wait(5)
        if path == "/v1/model/info":
            rows = [{"model_name": name, "litellm_params": {"api_base": self.api_base}} for name in ("whisper-1", "tts-1")]
            return json.dumps({"data": rows}).encode()
        if path.startswith("/v1/models?"):
            rows = [{"id": name, "metadata": {"fallbacks": self.fallbacks}} for name in ("whisper-1", "tts-1")]
            return json.dumps({"data": rows}).encode()
        if path == "/v1/audio/transcriptions":
            return json.dumps({"text": self.text, "language": self.language}).encode()
        if path == "/v1/audio/speech":
            return tone(self.spoken_seconds)
        if path == "/v1/responses":
            content = [{"type": "output_text", "text": self.answer}]
            return json.dumps({"status": self.status, "output": [{"type": "reasoning"}, {"type": "message", "content": content}]}).encode()
        if path == "/v1/toolsets":
            return json.dumps({"object": "list", "data": self.toolsets}).encode()
        return b"{}"

    def _handler(self):
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self):
                body = self.rfile.read(int(self.headers["Content-Length"]) if "Content-Length" in self.headers else 0)
                stand_in.seen.append((self.path, body))
                if stand_in.redirect:
                    self.send_response(307)
                    self.send_header("Location", stand_in.redirect + self.path)
                    self.end_headers()
                    return
                answer = stand_in.reply(self.path)
                self.send_response(500 if self.path in stand_in.broken else 200)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            do_GET = do_POST = _serve

            def log_message(self, *_):
                pass

        return Handler
