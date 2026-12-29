import base64
import contextlib
import http.client
import json
import secrets
import shutil
import socket
import time

from ..problem import NotReached, Refused
from .child import Child, folder_for, hand_in, short_lived, take_away
from .handshake import Handshake

PROGRAM = ("/usr/bin/node", "/opt/walle-wallet/hsd/node_modules/hsd/bin/spvnode")
PORTS = {"main": (12037, 12039), "testnet": (13037, 13039), "regtest": (14037, 14039)}
HERE = "127.0.0.1"
NOBODY = "127.0.0.1:1"
LIMIT = 120
STANDSTILL = 90
FETCHED_WITHIN = 50
PAUSE = 0.5
NAME = "walle"
SILENT = "The Handshake node does not answer, or it serves no light wallets. Nothing was paid."


class Trouble(Refused):
    """Args:
        status: what hsd answers. Its text stays inside, because it may repeat what it was given.
    """

    def __init__(self, status):
        super().__init__(f"The Handshake program refuses ({status}). Nothing was paid.")
        self.status = status


class Hsd:
    """Args:
        settings: the settings of the wallet.
        folder: where it keeps its files.
        way: how it reaches its node, or None for a run without a network.
        key: the key for its interface.
    """

    def __init__(self, settings, folder, way, key):
        self.settings = settings
        self.folder = folder
        self.way = way
        self.key = key
        self.network = settings.coins["handshake"].network.name
        self.node_port, self.wallet_port = PORTS[self.network]
        self.config = settings.run / "hsd" / "hsd.conf"
        self.child = Child(settings.account, self.command())

    def command(self):
        """Returns:
            The program and its arguments. It talks to one node only, and its interface listens inside the box only.
        """
        node = self.settings.coins["handshake"].server if self.way else NOBODY
        proxy = [f"--proxy={numbers_of(self.way.tor)}"] if self.way and self.way.tor else []
        chosen = [f"--network={self.network}", f"--prefix={self.folder}", f"--config={self.config}", f"--only={node}", *proxy]
        fixed = ["--no-dns", "--no-rs", "--listen=false", "--log-file=false", f"--http-host={HERE}", f"--wallet-http-host={HERE}"]
        return [*PROGRAM, *chosen, *fixed]

    def __enter__(self):
        folder_for(self.settings.account, self.folder)
        folder_for(self.settings.account, self.config.parent)
        hand_in(self.settings.account, self.config, f"api-key: {self.key}\nwallet-api-key: {self.key}\n".encode())
        try:
            self.child.start(self.folder, lambda: self.wallet("GET", "wallet"))
        finally:
            take_away(self.config)
        return self

    def __exit__(self, *_):
        with contextlib.suppress(Refused):
            self.node("stop")
        self.child.end()

    def talk(self, port, verb, path, body):
        """Args:
            port: the interface of the node or of the wallet in it.
            verb: GET, PUT or POST.
            path: what it is about.
            body: values. They stand in no command line, and they go to the program that this wallet started and to nobody else.

        Returns:
            The answer.
        """
        token = base64.b64encode(f"x:{self.key}".encode()).decode()
        line = http.client.HTTPConnection(HERE, port, timeout=LIMIT)
        try:
            line.connect()
            if not self.child.listens(port):
                raise Trouble("somebody else answers")
            line.request(verb, f"/{path}", json.dumps(body), {"Authorization": f"Basic {token}"})
            answer = line.getresponse()
            said = answer.read()
        except (OSError, http.client.HTTPException):
            raise Trouble("no answer") from None
        finally:
            line.close()
        if answer.status != http.client.OK:
            raise Trouble(answer.status)
        return json.loads(said)

    def wallet(self, verb, path, **body):
        return self.talk(self.wallet_port, verb, path, body)

    def ask(self, port, method, *values):
        answer = self.talk(port, "POST", "", {"method": method, "params": values})
        if answer["error"]:
            raise Trouble(method)
        return answer["result"]

    def node(self, method):
        return self.ask(self.node_port, method)

    def hand_over(self, raw):
        """Args:
            raw: a signed payment as hsd writes it.

        Returns:
            Whether another node fetched it. hsd answers as soon as one did, or after a minute when nobody came.
        """
        begun = time.monotonic()
        self.talk(self.node_port, "POST", "broadcast", {"tx": raw})
        return time.monotonic() - begun < FETCHED_WITHIN

    def is_good(self, address):
        return self.ask(self.node_port, "validateaddress", address)["isvalid"]

    def is_synced(self):
        """Returns:
            Whether the node and the wallet know each block the other side knows.
        """
        peers = self.node("getpeerinfo")
        height = self.node("getblockcount")
        return bool(peers) and height >= max(peer["startingheight"] for peer in peers) > 0 and self.wallet_height() == height

    def wait_for_node(self):
        height, since = None, time.monotonic()
        while not self.is_synced():
            now = self.node("getblockcount")
            if now != height:
                height, since = now, time.monotonic()
            if time.monotonic() - since > STANDSTILL:
                raise NotReached(SILENT)
            time.sleep(PAUSE)

    def wallet_height(self):
        return self.ask(self.wallet_port, "getwalletinfo")["height"]


def numbers_of(place):
    """Args:
        place: host and port.

    Returns:
        The same with the address in numbers, because hsd takes no name.
    """
    host, _, port = place.rpartition(":")
    return f"{socket.gethostbyname(host)}:{port}"


class HsdEngine:
    coin = "handshake"

    def __init__(self, settings):
        self.settings = settings
        self.folder = settings.state / "handshake"

    @contextlib.contextmanager
    def aside(self):
        with (
            short_lived(self.settings, "hsd-aside") as folder,
            Hsd(self.settings, folder, None, secrets.token_urlsafe(32)) as hsd,
        ):
            yield hsd

    def invent(self):
        """Returns:
            New words and the first address they build. The place where they are made lies in the memory and is gone afterwards.
        """
        with self.aside() as hsd:
            hsd.wallet("PUT", f"wallet/{NAME}")
            words = hsd.wallet("GET", f"wallet/{NAME}/master")["mnemonic"]["phrase"]
        return words, self.first_address(words)

    def first_address(self, words):
        with self.aside() as hsd:
            return create(hsd, words, secrets.token_urlsafe(32))

    @contextlib.contextmanager
    def online(self, record, way):
        """Args:
            record: the words and passwords of this coin.
            way: how the node is reached.

        Returns:
            A context with the open wallet.
        """
        if self.settings.coins["handshake"].server is None:
            raise Refused("No node for Handshake is named, so I ask nobody. The owner has to name one in WALLET_HANDSHAKE_NODE.")
        made = self.folder / "made"
        if not made.exists():
            shutil.rmtree(self.folder, ignore_errors=True)
            with Hsd(self.settings, self.folder, None, record.door) as hsd:
                create(hsd, record.words, record.lock)
            hand_in(self.settings.account, made, b"")
        with Hsd(self.settings, self.folder, way, record.door) as hsd:
            hsd.wait_for_node()
            yield Handshake(hsd, record, NAME)


def create(hsd, words, lock):
    """Args:
        hsd: the running program.
        words: the secret words.
        lock: the password of the wallet.

    Returns:
        The first address.
    """
    hsd.wallet("PUT", f"wallet/{NAME}", mnemonic=words, passphrase=lock)
    return hsd.wallet("GET", f"wallet/{NAME}/account/default")["receiveAddress"]
