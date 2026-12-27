import socket
import socketserver
import struct
import sys
import threading
from pathlib import Path

NOTES = Path("/practice/passed")
CONNECT = b"\x01"


def pump(source, target):
    while data := source.recv(65536):
        target.sendall(data)
    target.close()


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        line = self.request
        line.recv(2 + line.recv(2, socket.MSG_PEEK)[1])
        line.sendall(b"\x05\x00")
        _, wish, _, kind = struct.unpack("4c", line.recv(4, socket.MSG_WAITALL))
        if wish != CONNECT:
            line.sendall(b"\x05\x07\x00\x01" + bytes(6))
            return
        size = 4 if kind == b"\x01" else line.recv(1)[0]
        name = line.recv(size, socket.MSG_WAITALL)
        host = socket.inet_ntoa(name) if kind == b"\x01" else name.decode()
        port = struct.unpack(">H", line.recv(2, socket.MSG_WAITALL))[0]
        with NOTES.open("a", encoding="utf-8") as notes:
            notes.write(f"{host}:{port}\n")
        with socket.create_connection((host, port)) as far:
            line.sendall(b"\x05\x00\x00\x01" + bytes(6))
            threading.Thread(target=pump, args=(far, line), daemon=True).start()
            pump(line, far)


if __name__ == "__main__":
    socketserver.ThreadingTCPServer(("0.0.0.0", int(sys.argv[1])), Relay).serve_forever()
