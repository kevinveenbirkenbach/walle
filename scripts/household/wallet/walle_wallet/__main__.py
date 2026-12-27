import argparse
import os
import resource
import signal
import sys

from .commands import Commands
from .networks import PRACTICE
from .problem import Refused
from .purse import ENGINES, LIGHTNING, words_of
from .safe.store import alone
from .settings import load

SETTINGS = "/etc/walle-wallet/settings.json"
OPEN_MODE = 0o711
LEAVE = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)


def parser():
    top = argparse.ArgumentParser(prog="walle-wallet", description="The wallet of walle. It shows no secret words.")
    jobs = top.add_subparsers(dest="job", required=True)
    coins, wallets = [*ENGINES, LIGHTNING], list(ENGINES)
    make = jobs.add_parser("open", help="make the words, put them into the vault and lock a copy for the owner")
    make.add_argument("coin", choices=wallets)
    seen = jobs.add_parser("opened", help="the owner opened the sealed copy and names the first address")
    seen.add_argument("coin", choices=wallets)
    seen.add_argument("address")
    jobs.add_parser("look", help="how much is there, and what arrived")
    jobs.add_parser("ready", help="what is missing before real money")
    check = jobs.add_parser("settings", help="check the settings")
    check.add_argument("file")
    fresh = jobs.add_parser("address", help="a new address and its picture")
    fresh.add_argument("coin", choices=wallets)
    ask = jobs.add_parser("ask", help="an invoice for Lightning and its picture")
    ask.add_argument("amount")
    ask.add_argument("purpose")
    pay = jobs.add_parser("pay", help="prepare a payment; nothing is paid yet")
    pay.add_argument("coin", choices=coins)
    for name in ("address", "amount", "purpose"):
        pay.add_argument(name)
    asked_by(pay, "this is a second payment like the last one")
    send = jobs.add_parser("send", help="pay a prepared payment, once")
    send.add_argument("number", type=int)
    channel_parser(jobs.add_parser("channel", help="channels of Lightning"))
    return top


def asked_by(job, second):
    """Args:
        job: the parser of a command that spends money.
        second: what the option for a second time means here.
    """
    job.add_argument("--asked-by", required=True, metavar="WHO", help="walle, or the account of the owner that asked")
    job.add_argument("--second", action="store_true", help=second)


def channel_parser(channel):
    jobs = channel.add_subparsers(dest="channel_job", required=True)
    make = jobs.add_parser("open", help="put money into a channel")
    make.add_argument("node", help="key@host:port of the other side")
    make.add_argument("amount")
    asked_by(make, "one more channel with a node that has one")
    end = jobs.add_parser("close", help="both sides close the channel")
    end.add_argument("name")
    jobs.add_parser("look", help="the channels")


def carry_out(commands, wish):
    """Args:
        commands: the commands of the wallet.
        wish: what the command line asks for.
    """
    match wish.job:
        case "open" | "address":
            getattr(commands, wish.job)(wish.coin)
        case "opened":
            commands.opened(wish.coin, wish.address)
        case "look" | "ready":
            getattr(commands, wish.job)()
        case "ask":
            commands.ask(wish.amount, wish.purpose)
        case "pay":
            commands.pay(wish)
        case "send":
            commands.send(wish.number)
        case "channel":
            channel(commands, wish)


def channel(commands, wish):
    match wish.channel_job:
        case "open":
            commands.channel_open(wish)
        case "close":
            commands.channel_close(wish.name)
        case "look":
            commands.channel_look()


def coin_of(commands, wish):
    """Args:
        commands: the commands of the wallet.
        wish: what the command line asks for.

    Returns:
        The coin of this wish, or None when it has none.
    """
    if wish.job == "send":
        return next((each.coin for each in commands.book.payments if each.number == wish.number), None)
    return getattr(wish, "coin", None)


def run(settings, wish):
    """Args:
        settings: the settings of the wallet.
        wish: what the command line asks for.

    Returns:
        The exit status.
    """

    def say(line):
        print(f"[play money] {line}" if settings.stage == PRACTICE else line, flush=True)

    with alone(settings.state):
        commands, refused = Commands(settings, say), None
        coin = coin_of(commands, wish)
        try:
            carry_out(commands, wish)
        except Refused as why:
            refused = why
            say(str(why))
        commands.after(coin and words_of(coin), refused)
    return 1 if refused else 0


def leave(*_):
    for each in LEAVE:
        signal.signal(each, signal.SIG_IGN)
    sys.exit(1)


def end_in_order():
    for each in LEAVE:
        if signal.getsignal(each) != signal.SIG_IGN:
            signal.signal(each, leave)


def main():
    """Returns:
        The exit status: 0 when it is done, 1 when the wallet refused.
    """
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    end_in_order()
    wish = parser().parse_args()
    try:
        settings = load(wish.file if wish.job == "settings" else SETTINGS)
        if wish.job == "settings":
            print(f"The settings fit ({settings.stage}).")
            return 0
        for folder in (settings.state.parent, settings.state, settings.run):
            folder.mkdir(mode=OPEN_MODE, parents=True, exist_ok=True)
            folder.chmod(OPEN_MODE)
        return run(settings, wish)
    except Refused as why:
        print(why, flush=True)
        return 1
