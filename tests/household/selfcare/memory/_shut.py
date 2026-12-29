import socket
import subprocess
import sys


def main(words):
    """
    Args:
        words: the command. It can read its standard input, but not open it a second time, like root of a box.

    Returns:
        Its status.
    """
    ours, theirs = socket.socketpair()
    with ours, theirs:
        ours.sendall(sys.stdin.buffer.read())
        ours.shutdown(socket.SHUT_WR)
        return subprocess.run(words, stdin=theirs, check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
