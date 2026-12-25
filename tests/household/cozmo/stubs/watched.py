import os
import runpy
import sys

WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT


def see(event: str, details: tuple) -> None:
    if event == "open" and isinstance(details[2], int) and details[2] & WRITING:
        os.write(2, f"wrote {details[0]}\n".encode())


if __name__ == "__main__":
    sys.addaudithook(see)
    runpy.run_module("walle_cozmo.seat.web", run_name="__main__")
