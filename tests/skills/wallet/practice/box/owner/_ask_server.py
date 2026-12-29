import socket
import sys


def main(host, port):
    """Args:
        host: the wallet server.
        port: its port. The question comes through stdin and the answer goes to stdout.
    """
    with socket.create_connection((host, int(port)), timeout=10) as line, line.makefile("rw") as talk:
        talk.write(sys.stdin.read() + "\n")
        talk.flush()
        sys.stdout.write(talk.readline())


if __name__ == "__main__":
    main(*sys.argv[1:])
