import argparse
import fcntl
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

NAMESPACE = "walle-order"
BEGIN = "-----BEGIN WALLE ORDER-----"
STAMP = "%Y-%m-%dT%H:%M:%SZ"
LONGEST = 60 * 60
CLOCK_DRIFT = 30
NAME = r"[a-z0-9][a-z0-9-]{0,31}"
MARK = r"[0-9a-f]{12}"
TIME = r"[0-9]{4}(?:-[0-9]{2}){2}T[0-9]{2}(?::[0-9]{2}){2}Z"
MARKERS = ("begin walle order", "begin ssh signature", "end ssh signature")
BLOCK = re.compile(
    rf"^{BEGIN}\n(?P<order>.+?\n)"
    r"(?P<signature>-----BEGIN SSH SIGNATURE-----\n[A-Za-z0-9+/=\n]+\n-----END SSH SIGNATURE-----)$",
    re.DOTALL | re.MULTILINE,
)
ORDER = re.compile(
    rf"from: (?P<sender>{NAME})\nfor: (?P<mark>{MARK})\n"
    rf"written: (?P<written>{TIME})\nuntil: (?P<until>{TIME})\n"
    r"number: (?P<number>[0-9a-f]{32})\n\n(?P<text>.+)\n",
    re.DOTALL,
)
HELPER = re.compile(
    rf'{NAME} namespaces="{NAMESPACE}",valid-before="[0-9]{{8}}(?:[0-9]{{4}})?Z"'
    r" [a-z0-9@.-]+ [A-Za-z0-9+/=]+(?: .*)?"
)
HIDDEN = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u3164\ufe00-\ufe0e\uffa0\U000e0100-\U000e01ef]")
UNREADABLE_LIST = "the list of helpers cannot be read"
KEYGEN_REASONS = (
    ("incorrect signature", "the order was changed after it was signed"),
    ("namespace does not match", "the signature was made for another purpose"),
    ("has expired", "the key of this helper is past its end date"),
    ("bad options", UNREADABLE_LIST),
)
UNKNOWN_KEY = "the signature fits no key this helper has on the list"
DAMAGED = "the signature is damaged or cannot be checked"
OVER = "the time of the order is over"


class Refused(Exception):
    pass


class Box(NamedTuple):
    helpers: Path
    numbers: Path
    first_process: Path


class Numbers(NamedTuple):
    mark: str
    checked: int
    used: dict


class Order(NamedTuple):
    signed: str
    signature: str
    sender: str
    mark: str
    written: int
    until: int
    number: str
    text: str


BOX = Box(
    helpers=Path(__file__).resolve().parents[1] / "allowed_signers",
    numbers=Path.home() / ".local" / "state" / "walle" / "trusted-helper" / "numbers.json",
    first_process=Path("/proc/1/stat"),
)


def seconds(stamp):
    return int(datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc).timestamp())


def visible(text):
    return text.isprintable() and not HIDDEN.search(text)


def read_order(message):
    lowered = message.lower()
    if any(lowered.count(marker) > 1 for marker in MARKERS):
        raise Refused("the message holds more than one signed block")
    block = BLOCK.search(message)
    fields = ORDER.fullmatch(block["order"]) if block else None
    if not fields:
        raise Refused("the message holds no complete signed block")
    if not all(visible(line.replace("\t", " ")) for line in fields["text"].split("\n")):
        raise Refused("the order holds characters that nobody can see")
    try:
        written, until = seconds(fields["written"]), seconds(fields["until"])
    except ValueError:
        raise Refused("the order names an impossible time") from None
    return Order(
        block["order"],
        block["signature"],
        fields["sender"],
        fields["mark"],
        written,
        until,
        fields["number"],
        fields["text"],
    )


def read_message(path):
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise Refused("the message cannot be read") from None


def read_helpers(path):
    try:
        lines = path.read_bytes().decode("utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        raise Refused(UNREADABLE_LIST) from None
    if not all(map(visible, lines)):
        raise Refused(UNREADABLE_LIST)
    helpers = [line for line in lines if line.strip() and not line.startswith("#")]
    if not helpers:
        raise Refused("the list of helpers is empty")
    if not all(HELPER.fullmatch(line) for line in helpers):
        raise Refused(UNREADABLE_LIST)
    return "".join(f"{line}\n" for line in helpers)


def verify(order, helpers, folder):
    listed, signature = Path(folder, "helpers"), Path(folder, "signature")
    listed.write_text(helpers, encoding="utf-8")
    signature.write_text(f"{order.signature}\n", encoding="utf-8")
    command = ["ssh-keygen", "-Y", "verify", "-n", NAMESPACE]
    command += ["-I", order.sender, "-f", str(listed), "-s", str(signature)]
    return subprocess.run(command, input=order.signed.encode(), capture_output=True, check=False)


def check_signature(order, helpers):
    try:
        with tempfile.TemporaryDirectory() as folder:
            done = verify(order, helpers, folder)
    except OSError:
        raise Refused("ssh-keygen cannot check the signature here") from None
    if done.returncode:
        said = done.stderr.decode("utf-8", "replace")
        other = DAMAGED if said.strip() else UNKNOWN_KEY
        raise Refused(next((reason for sign, reason in KEYGEN_REASONS if sign in said), other))


@contextmanager
def locked(folder):
    handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield handle
    finally:
        os.close(handle)


def read_numbers(path):
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        used = {str(number): int(until) for number, until in kept["used"].items()}
        numbers = Numbers(re.fullmatch(MARK, kept["mark"])[0], int(kept["checked"]), used)
    except FileNotFoundError:
        raise Refused("the file of used numbers is missing") from None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
        raise Refused("the file of used numbers cannot be read") from None
    return numbers


def write_numbers(path, handle, numbers):
    draft = path.with_suffix(".new")
    with open(draft, "w", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as file:
        json.dump(numbers._asdict(), file)
        file.flush()
        os.fsync(file.fileno())
    os.replace(draft, path)
    os.fsync(handle)


def box_start(first_process):
    try:
        ticks = int(first_process.read_text(encoding="utf-8").rpartition(")")[2].split()[19])
    except (OSError, ValueError, IndexError):
        raise Refused("the start of the box cannot be read") from None
    return int(time.time() - time.clock_gettime(time.CLOCK_BOOTTIME) + ticks / os.sysconf("SC_CLK_TCK"))


def check_time(order, now, start, checked):
    problems = (
        (now < checked, "the clock runs behind the last check"),
        (not 0 < order.until - order.written <= LONGEST, f"the order must count for 1 to {LONGEST // 60} minutes"),
        (order.written > now + CLOCK_DRIFT, "the order was written in the future"),
        (now > order.until, OVER),
        (order.written <= start + CLOCK_DRIFT, "the order is older than the last start of the box, or less than a minute younger"),
    )
    for wrong, reason in problems:
        if wrong:
            raise Refused(reason)


def use_up(order, box):
    key = f"{order.sender} {order.number}"
    try:
        with locked(box.numbers.parent) as handle:
            now = int(time.time())
            numbers = read_numbers(box.numbers)
            if order.mark != numbers.mark:
                raise Refused("the order is for another box")
            if key in numbers.used:
                raise Refused("the order was used before")
            used = {**numbers.used, key: order.until}
            try:
                check_time(order, now, box_start(box.first_process), numbers.checked)
            except Refused:
                write_numbers(box.numbers, handle, numbers._replace(used=used))
                raise
            kept = {number: until for number, until in used.items() if until >= now}
            write_numbers(box.numbers, handle, Numbers(numbers.mark, now, kept))
    except FileNotFoundError:
        raise Refused("the file of used numbers is missing") from None
    except OSError:
        raise Refused("the file of used numbers cannot be written") from None
    if time.time() > order.until:
        raise Refused(OVER)


def check(message_file, box):
    order = read_order(read_message(message_file))
    check_signature(order, read_helpers(box.helpers))
    use_up(order, box)
    return order


def mark_of(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with locked(path.parent) as handle:
        try:
            return read_numbers(path).mark
        except Refused:
            fresh = Numbers(secrets.token_hex(6), 0, {})
            write_numbers(path, handle, fresh)
            return fresh.mark


def main(argv, box):
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("message", type=Path, nargs="?")
    action.add_argument("--mark", action="store_true")
    args = parser.parse_args(argv)
    if args.mark:
        print(mark_of(box.numbers))
        return 0
    try:
        order = check(args.message, box)
    except Refused as refusal:
        print(f"refused: {refusal}")
        return 1
    print(f"valid from {order.sender}\n{order.text}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(None, BOX))
