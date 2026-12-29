import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Stranger(BaseHTTPRequestHandler):
    """Args:
        request: what the wallet sends to a program that is not its own. All of it is written down.
    """

    def answer(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        with open(sys.argv[1], "a", encoding="utf-8") as notes:
            notes.write(f"{self.headers['Authorization']} {body.decode()}\n")
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    do_GET = do_PUT = do_POST = answer


if __name__ == "__main__":
    doors = [ThreadingHTTPServer(("127.0.0.1", int(port)), Stranger) for port in sys.argv[2:]]
    for door in doors:
        threading.Thread(target=door.serve_forever).start()
