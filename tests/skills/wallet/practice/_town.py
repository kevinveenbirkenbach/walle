import json
import os
import re
import subprocess
import time
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGE = "walle-wallet-practice"
BITCOIN = "bitcoin/bitcoin:32.1@sha256:4c7b3041e3be2f48ed8422d235067d583f5bc37d157682932a29fa4f437dfec8"
SERVER = "lukechilds/electrumx:v1.18.0@sha256:c7e630b2ab68545a43907724d9e8b80b105c253ee9794bfa0658ada031a0d22d"
NODE = ("-regtest", "-server", "-rpcuser=play", "-rpcpassword=play", "-rpcallowip=0.0.0.0/0", "-rpcbind=0.0.0.0")
NODE_MORE = ("-fallbackfee=0.00001", "-txindex=1")
SITE = "/opt/walle-wallet/program"
SETTINGS = "/etc/walle-wallet/settings.json"
STATE = "/var/lib/walle-wallet/practice"
SHARED = "/srv/walle-shared"
MARK = "/run/walle-vpn"
NOTES, STOP, OLD = "/practice/notes", "/practice/stop", "/practice/old.tar"
OWN_KEY = "/root/key.txt"
TOR = "9050"
WAIT = 120


def try_docker(*command, given=None):
    """Args:
        command: what docker shall do.
        given: text for its stdin.

    Returns:
        The finished process, also when it failed.
    """
    return subprocess.run(["docker", *command], input=given, capture_output=True, text=True, check=False)


def docker(*command, given=None):
    """Args:
        command: what docker shall do.
        given: text for its stdin.

    Returns:
        The finished process. A failure is an error.
    """
    done = try_docker(*command, given=given)
    if done.returncode != 0:
        raise RuntimeError(f"docker {command[0]} {command[1]}: {done.stderr[-2000:]}")
    return done


def wait_for(true, what):
    """Args:
        true: a function without arguments.
        what: what it waits for.

    Returns:
        The first true answer.
    """
    deadline = time.monotonic() + WAIT
    while time.monotonic() < deadline:
        found = true()
        if found:
            return found
        time.sleep(0.5)
    raise RuntimeError(f"{what} did not happen")


class Town:
    def __init__(self):
        self.name = f"wallet-{uuid.uuid4().hex[:8]}"
        self.places = []
        docker("network", "create", "--internal", self.name)
        docker("volume", "create", f"{self.name}-cloud")

    def start(self, place, image, *options, command=()):
        """Args:
            place: the name of the computer in this town.
            image: what runs on it.
            options: more options for docker.
            command: what it runs.
        """
        where = ["--name", f"{self.name}-{place}", "--network", self.name, "--network-alias", place]
        docker("run", "--detach", "--init", *where, *options, image, *command)
        self.places.append(place)

    def lose(self, place):
        docker("rm", "--force", f"{self.name}-{place}")
        self.places.remove(place)

    def on(self, place, *command, given=None):
        return docker("exec", "--interactive", f"{self.name}-{place}", *command, given=given)

    def try_on(self, place, *command, given=None):
        return try_docker("exec", "--interactive", f"{self.name}-{place}", *command, given=given)

    def leave_only(self, place, friend):
        """Args:
            place: a computer that leaves the network of this town.
            friend: the only computer it can still reach.
        """
        aside = f"{self.name}-aside"
        docker("network", "create", "--internal", aside)
        for each in (place, friend):
            docker("network", "connect", "--alias", each, aside, f"{self.name}-{each}")
        docker("network", "disconnect", self.name, f"{self.name}-{place}")

    def close(self):
        for place in list(self.places):
            self.lose(place)
        docker("network", "rm", "--force", f"{self.name}-aside")
        docker("volume", "rm", "--force", f"{self.name}-cloud")
        docker("network", "rm", self.name)

    def add_network(self):
        self.start("chain", BITCOIN, command=[*NODE, *NODE_MORE])
        where = "DAEMON_URL=http://play:play@chain:18443"
        more = ("COIN=Bitcoin", "NET=regtest", "SERVICES=tcp://:50001", "DB_DIRECTORY=/data")
        self.start("server", SERVER, *(part for each in (where, *more) for part in ("--env", each)))
        wait_for(lambda: self.try_on("chain", *self.node("getblockchaininfo")).returncode == 0, "the start of the node")
        self.bitcoin("createwallet", "play")
        self.mine(110)

    @staticmethod
    def node(*command):
        return ["bitcoin-cli", "-regtest", "-rpcuser=play", "-rpcpassword=play", *command]

    def bitcoin(self, *command):
        return self.on("chain", *self.node(*command)).stdout.strip()

    def mine(self, blocks):
        self.bitcoin("-generate", str(blocks))

    def server_height(self):
        """Returns:
            How many blocks the wallet server knows.
        """
        asked = json.dumps({"id": 1, "method": "blockchain.headers.subscribe", "params": []})
        said = self.try_on("owner", "python3", "-I", "/practice/owner/_ask_server.py", "server", "50001", given=asked).stdout
        return json.loads(said)["result"]["height"] if said else None

    def give(self, address, amount):
        return self.bitcoin("sendtoaddress", address, amount)


class Box:
    """Args:
        town: where the box stands.
    """

    def __init__(self, town):
        self.town = town
        self.said = ""
        self.tunnel = True
        self.unpack()

    def unpack(self):
        self.town.start("box", IMAGE, "--cap-add", "SYS_PTRACE", "--tmpfs", "/run", "--volume", f"{self.town.name}-cloud:/cloud")
        self.run("tee", "/practice/vault.key", given="the key of the vault\n")
        if self.attempt("test", "-e", "/cloud/walle.kdbx").returncode != 0:
            self.run(
                "keepassxc-cli", "db-create", "--set-password", "/cloud/walle.kdbx", given="the key of the vault\nthe key of the vault\n"
            )
        self.without(os.environ.get("WITHOUT"))
        self.run("touch", "/practice/started")
        self.vpn(True)

    def without(self, protection):
        """Args:
            protection: a file of the folder without, or None. It takes one protection out of the program.
        """
        if protection:
            self.run("tee", f"{SITE}/without.py", given=(HERE / "without" / protection).read_text(encoding="utf-8"))
            self.run("cp", "/practice/_start_without.py", f"{SITE}/__main__.py")

    def run(self, *command, given=None):
        return self.town.on("box", *command, given=given)

    def attempt(self, *command):
        return self.town.try_on("box", *command)

    def vpn(self, runs):
        """Args:
            runs: whether the Pi says from now on that the tunnel stands.
        """
        self.tunnel = runs
        self.run(*(("touch", MARK) if runs else ("rm", "--force", MARK)))

    def set(self, **new):
        """Args:
            new: settings of the wallet that change.
        """
        found = json.loads(self.run("cat", SETTINGS).stdout)
        self.run("tee", SETTINGS, given=json.dumps(found | new))

    def wallet(self, *command):
        """Args:
            command: what walle-wallet shall do.

        Returns:
            The finished process. All places where a secret could lie were searched meanwhile and afterwards.
        """
        if self.tunnel:
            self.vpn(True)
        docker("exec", "--detach", f"{self.town.name}-box", "python3", "-I", "/practice/_watch.py", NOTES, STOP)
        done = self.attempt("walle-wallet", *command)
        self.run("touch", STOP)
        wait_for(lambda: self.attempt("test", "!", "-e", STOP).returncode == 0, "the end of the watch")
        self.said = done.stdout + done.stderr
        found = json.loads(self.run("python3", "-B", "/practice/_leaks.py", NOTES, given=self.said).stdout)
        if found["places"]:
            raise AssertionError(f"walle-wallet {command[0]} leaves a secret in {found['places']}")
        return done

    def chat(self):
        """Returns:
            Each line the owner got.
        """
        return self.attempt("cat", "/practice/chat").stdout.splitlines()

    def copy_state(self):
        self.run("tar", "-cf", OLD, "-C", "/", STATE.lstrip("/"))

    def go_back(self):
        self.run("rm", "-rf", STATE)
        self.run("tar", "-xf", OLD, "-C", "/")

    def ask_vault(self, **wish):
        return json.loads(self.run("bash", "/practice/vault.sh", given=json.dumps(wish)).stdout)

    def in_vault(self, name):
        return self.ask_vault(do="read", entry=f"Wallet/practice-{name}")["value"]


class Desk:
    """Args:
        town: where it stands.
        place: the computer it runs on.
        folder: where this Electrum keeps its files.
    """

    def __init__(self, town, place, folder):
        self.town = town
        self.place = place
        self.folder = folder

    def ask(self, job, values):
        done = self.town.on(self.place, "python3", "-I", "/practice/owner/_electrum_desk.py", self.folder, job, given=json.dumps(values))
        return json.loads(done.stdout)

    def start(self, **more):
        self.ask("start", more)

    def call(self, method, **values):
        answer = self.ask(method, values)
        if "error" in answer:
            raise RuntimeError(f"{method}: {json.dumps(answer['error'])[:1500]}")
        return answer["result"]


class Owner:
    """Args:
        town: where the empty computer of the owner stands.
    """

    def __init__(self, town):
        self.town = town
        town.start("owner", IMAGE)
        made = town.on("owner", "age-keygen", "--output", OWN_KEY).stderr
        self.public = made.partition("age1")[1] + made.partition("age1")[2].strip()

    def unlock(self, letter, key):
        """Args:
            letter: the text of a sealed copy.
            key: the file with the secret key.

        Returns:
            What the letter says, or None when the key does not fit.
        """
        done = self.town.try_on("owner", "age", "--decrypt", "--identity", key, given=letter)
        return done.stdout if done.returncode == 0 else None

    def other_key(self):
        """Returns:
            The file with another secret key, and its public part.
        """
        self.town.on("owner", "rm", "--force", "/root/other.txt")
        made = self.town.on("owner", "age-keygen", "--output", "/root/other.txt").stderr
        return "/root/other.txt", made.partition("age1")[1] + made.partition("age1")[2].strip()

    def first_address(self, words):
        """Args:
            words: what stood in the sealed copy.

        Returns:
            The first address of the wallet that Electrum builds from it on this empty computer.
        """
        desk = Desk(self.town, "owner", "/root/electrum")
        desk.start(offline=True)
        desk.call("restore", text=words, wallet_path="/root/restored", password="x")
        desk.call("load_wallet", wallet_path="/root/restored", password="x")
        found = desk.call("listaddresses", receiving=True, wallet_path="/root/restored")[0]
        desk.call("stop")
        self.town.on("owner", "rm", "-rf", "/root/restored", "/root/electrum")
        return found

    def first_handshake_address(self, words):
        """Args:
            words: what stood in the sealed copy.

        Returns:
            The first address of the wallet that hsd builds from it on this empty computer.
        """
        return self.town.on("owner", "python3", "-I", "/practice/owner/_hsd_desk.py", given=words).stdout


def line_of(letter, name):
    return next(line.partition(": ")[2] for line in letter.splitlines() if line.startswith(f"{name}: "))


class Play(unittest.TestCase):
    network = False

    @classmethod
    def setUpClass(cls):
        cls.town = Town()
        cls.addClassCleanup(cls.town.close)
        if cls.network:
            cls.town.add_network()
        cls.owner = Owner(cls.town)

    def new_box(self):
        """Returns:
            A new box with a new vault.
        """
        if "box" in self.town.places:
            self.town.on("box", "rm", "--force", "/cloud/walle.kdbx")
            self.town.lose("box")
        box = Box(self.town)
        box.set(owner_key=self.owner.public)
        return box

    def done(self, box, *command):
        """Args:
            box: the box of walle.
            command: what walle-wallet shall do, and does.

        Returns:
            What it says.
        """
        self.assertEqual(0, box.wallet(*command).returncode, box.said)
        return box.said

    def refused(self, box, *command):
        """Args:
            box: the box of walle.
            command: what walle-wallet shall refuse.

        Returns:
            What it says.
        """
        self.assertEqual(1, box.wallet(*command).returncode, box.said)
        self.assertNotIn("Traceback", box.said)
        return box.said

    def number(self, box, *order):
        """Args:
            box: the box of walle.
            order: coin, address, amount and purpose of a payment, and more options.

        Returns:
            The number that sends it.
        """
        asked = () if "--asked-by" in order else ("--asked-by", "walle")
        return re.search(r"Payment (\d+):", self.done(box, "pay", *order, *asked))[1]

    def funded_box(self, amount):
        """Args:
            amount: how much play money the bank gives.

        Returns:
            A new box with an open wallet and money in it.
        """
        box = self.new_box()
        self.open_wallet(box, "bitcoin")
        self.town.give(self.done(box, "address", "bitcoin").split()[2], amount)
        self.mine(1)
        self.done(box, "look")
        return box

    def leave_only_tor(self, box):
        """Args:
            box: the box of walle. Tor is the only computer it reaches until this play ends.
        """
        self.town.start("tor", IMAGE, command=["python3", "-I", "/practice/owner/_tor.py", TOR])
        self.addCleanup(self.town.lose, "tor")
        box.set(tor=f"tor:{TOR}")
        self.town.leave_only("box", "tor")

    def mine(self, blocks):
        """Args:
            blocks: how many blocks the network finds. The wallet server knows them all at the end.
        """
        self.town.mine(blocks)
        wanted = int(self.town.bitcoin("getblockcount"))
        wait_for(lambda: self.town.server_height() == wanted, "the news of the new blocks")

    def letter(self, box, name):
        return self.owner.unlock(self.copy(box, name), OWN_KEY)

    @staticmethod
    def copy(box, name):
        return box.run("cat", f"{SHARED}/walle-wallet-practice-{name}.age").stdout

    def open_wallet(self, box, coin):
        """Args:
            box: the box of walle.
            coin: bitcoin or handshake. Its wallet is made, and the owner opens the sealed copy.

        Returns:
            The first address.
        """
        self.done(box, "open", coin)
        build = self.owner.first_address if coin == "bitcoin" else self.owner.first_handshake_address
        first = build(line_of(self.letter(box, f"{coin}-words"), "Words"))
        self.done(box, "opened", coin, first)
        return first
