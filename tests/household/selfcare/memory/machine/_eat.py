import sys
import time

PART = 4 << 20
PAGE = 4096


def eat(most, pause):
    """Args:
        most: MiB he holds in the end.
        pause: seconds between two bites.
    """
    held = []
    while len(held) * PART < most << 20:
        bite = bytearray(PART)
        bite[::PAGE] = b"x" * (PART // PAGE)
        held.append(bite)
        time.sleep(pause)
    time.sleep(3600)


if __name__ == "__main__":
    eat(int(sys.argv[1]), float(sys.argv[2]))
