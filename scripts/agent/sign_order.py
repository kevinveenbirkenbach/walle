import argparse
import importlib
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "inner" / "skills" / "care" / "walle-order-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

check_order = importlib.import_module("check_order")


def name(value):
    if not re.fullmatch(check_order.NAME, value):
        raise argparse.ArgumentTypeError("a name has 1 to 32 of the characters a-z, 0-9 and -")
    return value


def mark(value):
    if not re.fullmatch(check_order.MARK, value):
        raise argparse.ArgumentTypeError("the mark of a box has 12 of the characters 0-9 and a-f; check_order.py --mark prints it")
    return value


def stamp(moment):
    return time.strftime(check_order.STAMP, time.gmtime(moment))


def write_order(sender, box_mark, written, until, text):
    lines = [line.rstrip() for line in text.strip().split("\n")]
    head = [f"from: {sender}", f"for: {box_mark}", f"written: {stamp(written)}", f"until: {stamp(until)}"]
    return "\n".join([*head, f"number: {secrets.token_hex(16)}", "", *lines, ""])


def sign(key, namespace, order):
    command = ["ssh-keygen", "-Y", "sign", "-q", "-f", str(key), "-n", namespace]
    done = subprocess.run(command, input=order.encode(), stdout=subprocess.PIPE, check=False)
    if done.returncode:
        sys.exit("ssh-keygen did not sign the order")
    return f"{check_order.BEGIN}\n{order}{done.stdout.decode()}"


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="sender", type=name, required=True)
    parser.add_argument("--for", dest="mark", type=mark, required=True)
    parser.add_argument("--minutes", type=int, required=True)
    parser.add_argument("key", type=Path)
    parser.add_argument("text", type=Path)
    args = parser.parse_args(argv)
    if not 0 < args.minutes * 60 <= check_order.LONGEST:
        parser.error(f"--minutes must be 1 to {check_order.LONGEST // 60}")
    text = args.text.read_bytes().decode("utf-8")
    if not text.strip():
        parser.error("the text is empty")
    now = int(time.time())
    order = write_order(args.sender, args.mark, now, now + args.minutes * 60, text)
    block = sign(args.key, check_order.NAMESPACE, order)
    try:
        check_order.read_order(block)
    except check_order.Refused as refusal:
        sys.exit(f"walle would refuse this: {refusal}")
    print(block, end="")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(None)
