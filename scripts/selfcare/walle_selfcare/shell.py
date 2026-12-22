import contextlib
import os
import signal
import subprocess
import sys
import threading

LIMIT = 1024 * 1024


class CommandError(Exception):
    pass


def end(process):
    """Args:
        process: the started command, whose whole process group is killed.
    """
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


def feed(process, text):
    """Args:
        process: the started command.
        text: what it reads on standard input.
    """
    with contextlib.suppress(BrokenPipeError):
        process.stdin.write(text.encode())
    with contextlib.suppress(BrokenPipeError):
        process.stdin.close()


def run(command, seconds, text):
    """Args:
        command: program and arguments as a list, never a shell line.
        seconds: time after which the command is killed.
        text: what the command reads on standard input.

    Returns:
        What the command wrote on standard output.

    Raises:
        CommandError: it is missing, ran too long, wrote too much or failed.
    """
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as error:
        raise CommandError(f"{command[0]}: {error.strerror}") from error
    timer = threading.Timer(seconds, end, [process])
    timer.start()
    try:
        feed(process, text)
        output = process.stdout.read(LIMIT + 1)
        if len(output) > LIMIT:
            end(process)
        code = process.wait()
    finally:
        timer.cancel()
        process.stdout.close()
    if len(output) > LIMIT:
        raise CommandError(f"{command[0]}: wrote more than {LIMIT} bytes")
    if code != 0:
        raise CommandError(f"{command[0]}: ended with status {code}")
    return output.decode("utf-8", errors="replace")


def note(text):
    """Args:
        text: one line for the system log.
    """
    print(text, file=sys.stderr, flush=True)
