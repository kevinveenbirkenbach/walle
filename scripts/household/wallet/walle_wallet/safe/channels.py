import contextlib
import json

from ..engine.lightning import DONE
from ..money import shown, smallest
from ..problem import Refused
from .seal import lock_for_owner
from .turn import Turn

BACKUPS = "lightning-channels"
GONE = "REDEEMED"
ASKED = "walle asks the other side to close the channel {name} and to pay the money out."
SILENT = "The other side of the channel {name} does not answer. I ask again the next time."
LETTER = """walle's channel backup for Lightning

It is of use only together with the words of the Bitcoin wallet. It lets you ask the other side to close the channel.

Channel: {point}
Backup: {backup}

What to do with it stands in docs/guide/wallet.md of the walle repository.
"""


def short(point):
    return point[:8]


class Channels:
    """Args:
        purse: the settings, the vault and the wallet programs.
        say: takes one line for walle.
        came_home: is called when the money of a lost channel is back.
    """

    def __init__(self, purse, say, came_home):
        self.settings = purse.settings
        self.vault = purse.vault
        self.engine = purse.engines["bitcoin"]
        self.say = say
        self.came_home = came_home
        self.turn = Turn(self.vault, self.settings.state / "turn.json")

    def backups(self):
        """Returns:
            The backup of each channel that is not closed yet, by its name.
        """
        found = self.vault.read(BACKUPS)
        return {} if found is None else json.loads(found)

    def keep(self, new):
        """Args:
            new: channel backups by name. They go into the vault first and then to the owner.
        """
        kept = self.backups()
        if not new.keys() <= kept.keys():
            self.vault.put(BACKUPS, json.dumps(new | kept))
        for point, backup in (new | kept).items():
            lock_for_owner(self.settings, f"channel-{short(point)}", LETTER.format(point=point, backup=backup), point)

    def drop(self, points):
        left = {point: backup for point, backup in self.backups().items() if point not in points}
        self.vault.put(BACKUPS, json.dumps(left))

    @contextlib.contextmanager
    def online(self, record, way):
        """Args:
            record: the words and passwords of the wallet.
            way: how the server is reached.

        Returns:
            A context with the open wallet: the normal one and its Lightning side.
        """
        number = self.turn.number()
        if number is not None and not self.turn.is_fresh(number):
            self.keep(self.engine.take_backups(record))
            self.engine.forget()
        with (
            self.turn.counted(number, lambda: self.engine.ended_well),
            self.engine.online(record, way) as (chain, lightning),
        ):
            if number is not None:
                self.look_after(lightning)
            yield chain, lightning

    def look_after(self, lightning):
        """Args:
            lightning: the Lightning side of the open wallet. Each channel in it has a backup, and each lost one comes home.
        """
        self.keep({row["channel_point"]: lightning.backup(row["channel_point"]) for row in lightning.channels()})
        live, lost = lightning.states()
        kept = self.backups()
        closed = {point for point in lost if lost[point] in DONE}
        home = {point for point in kept.keys() - live.keys() - closed if self.is_home(lightning, point, kept[point])}
        if closed | home:
            self.came_home()
        gone = home | {point for point in kept.keys() & live.keys() if live[point] == GONE}
        if gone:
            self.drop(gone)

    def is_home(self, lightning, point, backup):
        """Args:
            lightning: the Lightning side of the open wallet.
            point: a lost channel. While it is open, the other side is asked to close it.
            backup: its backup, which goes back into the wallet first.

        Returns:
            Whether its money lies safely in the normal wallet.
        """
        lightning.put_back(backup)
        if lightning.is_spent(point):
            return lightning.is_settled(point)
        heard = lightning.ask_to_close(point)
        self.say((ASKED if heard else SILENT).format(name=short(point)))
        return False

    def open(self, purse, order):
        """Args:
            purse: the wallet that pays into the channel.
            order: node, amount, asked_by and second.

        Returns:
            The name of the channel, how much went into it, and about what the network took for it.
        """
        self.settings.need_asker(order.asked_by)
        wanted = smallest("lightning", order.amount)
        self.turn.begin_use()
        with purse.online("lightning") as lightning:
            self.need_room(lightning, wanted)
            if lightning.knows(order.node) and not order.second:
                raise Refused("There is a channel with this node already. Say --second when you want one more. I open no channel.")
            fee = lightning.opening_fee(wanted)
            point = lightning.open(order.node, wanted)
            self.keep({point: lightning.backup(point)})
        return short(point), wanted, fee

    def need_room(self, lightning, wanted):
        most = smallest("lightning", self.settings.lightning_most)
        used = sum(row["capacity"] for row in lightning.channels())
        if used + wanted > most:
            raise Refused(
                f"At most {shown('lightning', most)} may lie in Lightning, and {shown('lightning', used)} lie there already. "
                "I open no channel."
            )
