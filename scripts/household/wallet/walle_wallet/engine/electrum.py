import base64
import contextlib
import http.client
import json
import secrets
import socket

from ..problem import NotReached, Refused
from .chain import Bitcoin
from .child import Child, folder_for, hand_in, short_lived, take_away, wait_until
from .lightning import Lightning

PROGRAM = "/usr/bin/electrum"
CONFIG_VERSION = 3
LIMIT = 300
SYNC_WITHIN = 90
SILENT = "The wallet server does not answer. Nothing was paid."


class Line(http.client.HTTPConnection):
    """Args:
        path: the socket of the wallet program.
    """

    def __init__(self, path):
        super().__init__("wallet", timeout=LIMIT)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(LIMIT)
        self.sock.connect(self.path)


class Trouble(Refused):
    """Args:
        kind: the name of the error in Electrum. Its text stays inside, because it may repeat what it was given.
    """

    def __init__(self, kind):
        super().__init__(f"The wallet program refuses ({kind}). Nothing was paid.")
        self.kind = kind


class Silent(NotReached):
    def __init__(self):
        super().__init__("The wallet program does not answer in time. Look into the wallet before you try it again.")


class Electrum:
    """Args:
        settings: the settings of the wallet.
        folder: where it keeps its files.
        way: how it reaches its server, or None for a run without a network.
    """

    def __init__(self, settings, folder, way):
        self.settings = settings
        self.folder = folder
        self.way = way
        self.network = settings.coins["bitcoin"].network.name
        self.socket = settings.run / "electrum" / "door.sock"
        self.key = secrets.token_urlsafe(32)
        self.wallet = folder / "wallet"
        self.child = Child(settings.account, self.command())
        self.ended = True

    def command(self):
        chain = [] if self.network == "mainnet" else [f"--{self.network}"]
        offline = [] if self.way else ["--offline"]
        return [PROGRAM, *chain, *offline, "-D", str(self.folder), "daemon"]

    def config(self):
        """Returns:
            The settings of Electrum. The key is new for each run and holds only until it ends.
        """
        server = self.settings.coins["bitcoin"].server
        found = {
            "config_version": CONFIG_VERSION,
            "rpcuser": "walle",
            "rpcpassword": self.key,
            "rpcsock": "unix",
            "rpcsockpath": str(self.socket),
            "check_updates": False,
            "log_to_file": False,
            "auto_connect": server is None,
            "use_recoverable_channels": True,
        }
        if server is not None:
            found |= {"server": server, "oneserver": True}
        if self.way and self.way.tor:
            found |= {"proxy": f"socks5:{self.way.tor}", "enable_proxy": True}
        return found

    def __enter__(self):
        home = self.folder if self.network == "mainnet" else self.folder / self.network
        folder_for(self.settings.account, self.folder)
        folder_for(self.settings.account, home)
        folder_for(self.settings.account, self.socket.parent)
        for left in (self.socket, home / "daemon"):
            take_away(left)
        hand_in(self.settings.account, home / "config", json.dumps(self.config()).encode())
        self.child.start(self.folder, lambda: self.say("ping", {}))
        self.ended = False
        return self

    def __exit__(self, *_):
        with contextlib.suppress(Refused):
            self.call("stop")
        self.ended = self.child.end()

    def call(self, method, **values):
        """Args:
            method: a command of Electrum.
            values: its values. They go through a socket that only this user and root can open.

        Returns:
            The answer.
        """
        try:
            return self.say(method, values)
        except (OSError, ValueError):
            raise Silent from None

    def say(self, method, values):
        token = base64.b64encode(f"walle:{self.key}".encode()).decode()
        line = Line(self.socket)
        try:
            body = json.dumps({"id": 1, "method": method, "params": values})
            line.request("POST", "/", body, {"Authorization": f"Basic {token}"})
            answer = json.loads(line.getresponse().read())
        finally:
            line.close()
        if "error" in answer:
            raise Trouble(kind_of(answer["error"]))
        return answer["result"]

    def on(self, method, **values):
        return self.call(method, wallet_path=str(self.wallet), **values)

    def restore(self, record):
        self.on("restore", text=record.words, password=record.lock)

    def load(self, record):
        self.on("load_wallet", password=record.lock)

    def wait_for_server(self):
        wait_until(self.is_synced, SYNC_WITHIN, SILENT)

    def is_synced(self):
        said = self.call("getinfo")
        return said["connected"] and 0 < said["server_height"] <= said["blockchain_height"] and self.on("is_synchronized")


def kind_of(error):
    """Args:
        error: the error of Electrum.

    Returns:
        The name of the error and nothing it holds.
    """
    if "data" not in error:
        return f"code {error['code']}"
    return error["data"]["exception"].partition("(")[0]


class ElectrumEngine:
    coin = "bitcoin"

    def __init__(self, settings):
        self.settings = settings
        self.folder = settings.state / "bitcoin"
        self.ended_well = True

    @contextlib.contextmanager
    def aside(self):
        with short_lived(self.settings, "electrum-aside") as folder, Electrum(self.settings, folder, None) as electrum:
            yield electrum

    def invent(self):
        """Returns:
            New words and the first address they build. Both exist in the memory only.
        """
        with self.aside() as electrum:
            words = electrum.call("make_seed", seed_type="segwit")
        return words, self.first_address(words)

    def first_address(self, words):
        lock = secrets.token_urlsafe(32)
        with self.aside() as electrum:
            electrum.on("restore", text=words, password=lock)
            electrum.on("load_wallet", password=lock)
            return electrum.on("listaddresses", receiving=True)[0]

    @contextlib.contextmanager
    def online(self, record, way):
        """Args:
            record: the words and passwords of this coin.
            way: how the server is reached.

        Returns:
            A context with the open wallet.
        """
        electrum = Electrum(self.settings, self.folder, way)
        try:
            with electrum:
                if not electrum.wallet.exists():
                    electrum.restore(record)
                electrum.load(record)
                electrum.wait_for_server()
                yield Bitcoin(electrum, record), Lightning(electrum, record)
        finally:
            self.ended_well = electrum.ended

    def take_backups(self, record):
        """Args:
            record: the words and passwords of this coin.

        Returns:
            The backup of each channel in the wallet file, by its name. This run has no network, so it can publish nothing.
        """
        with Electrum(self.settings, self.folder, None) as electrum:
            if not electrum.wallet.exists():
                return {}
            electrum.load(record)
            lightning = Lightning(electrum, record)
            return {row["channel_point"]: lightning.backup(row["channel_point"]) for row in lightning.channels()}

    def forget(self):
        (self.folder / "wallet").unlink(missing_ok=True)

