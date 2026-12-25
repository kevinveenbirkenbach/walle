from __future__ import annotations

import time
from zoneinfo import available_timezones

from ..walle_home import policy as rulebook
from ..walle_home.policy import CLOCK, LAMP, SOCKET
from ..walle_home.rules import dangers
from . import chat, lan, zigbee
from .book import Book, Safe, Secrets
from .hub import Hub, HubError, ensure_tools
from .pairing import Pairing
from .terminal import Stop, Terminal

PORT = "/dev/zigbee"
SETTLE_SECONDS = 6
NO_ZONE = "UTC"
ZONE = "Your time zone, like Europe/Berlin:"


def _clock(terminal: Terminal, question: str) -> str:
    while not CLOCK.fullmatch(answer := terminal.text(question)):
        terminal.tell("Please type it like 22:00.")
    return answer


class Stages:
    def __init__(self, terminal: Terminal, hub: Hub, book: Book, safe: Safe) -> None:
        """
        Args:
            terminal: asks the owner.
            hub: the connection to Home Assistant.
            book: the policy file.
            safe: encrypts the files next to it.
        """
        folder = book.path.parent
        self._terminal = terminal
        self._hub = hub
        self._book = book
        self._secrets = Secrets(safe, folder / "secrets.yml")
        self._safe = safe
        self._network = folder / "zigbee-network.json"
        self._ways = folder / "lan.yml"

    def sign_in(self) -> None:
        self._terminal.step("Home Assistant")
        self._terminal.tell(
            "Sign in once as the owner of Home Assistant. I keep neither of them.",
            "docs/household/smart-home.md shows how to see the name and the password.",
        )
        name = self._terminal.text("Name:")
        self._hub.login(name, self._terminal.secret("Password (not shown):"))
        ensure_tools(self._hub)

    def run(self) -> None:
        self.sign_in()
        if not self._book.exists:
            self._night()
        self._zone()
        settings, token = self._book.open().chat, self._secrets.chat_token
        if settings is None or token is None:
            self._chat()
        else:
            self._people(settings, token)
        self._save()
        self._terminal.step("Zigbee")
        if not zigbee.ready(self._hub):
            self._terminal.tell("I set up the stick. This takes a minute.")
            old = self._safe.read(self._network) if self._network.exists() else None
            zigbee.begin(self._hub, PORT, old)
        self._network_now()
        pairing = Pairing(self._terminal, self._hub, self._book)
        pairing.run()
        pairing.others()
        self._keep_network()
        self._alarms()
        self._next_stage()
        self._look_around()

    def _save(self) -> None:
        self._hub.save("secrets.yml", self._secrets.for_home())
        self._hub.save("policy.yml", self._book.text)

    def _look_around(self) -> None:
        self._terminal.step("Devices in your home network")
        if not self._terminal.yes("Shall I look for devices that need no cloud?"):
            return
        try:
            listing = lan.look()
        except Stop as err:
            self._terminal.tell(f"I skip it: {err}.")
            return
        found = lan.usable(listing, self._hub.integrations())
        if lan.choose(self._terminal, found, self._ways):
            self._terminal.tell("Now run make deploy-home; it opens the way to them.")

    def _night(self) -> None:
        self._terminal.step("Your night")
        self._terminal.tell(
            "At night I make noise for smoke, gas, water and an open fridge only.",
            "Everything else that cannot wait stands in Home Assistant,",
            "and comes as a message too when you connect a chat.",
        )
        begin = _clock(self._terminal, "When does your night begin, like 22:00?")
        end = _clock(self._terminal, "When does it end, like 07:00?")
        self._book.begin({"from": begin, "to": end})

    def _zone(self) -> None:
        if self._hub.ask("get_config")["time_zone"] != NO_ZONE:
            return
        while (zone := self._terminal.text(ZONE)) not in available_timezones():
            self._terminal.tell("I do not know that one. Look for your capital.")
        self._hub.ask("config/core/update", time_zone=zone)

    def _chat(self) -> None:
        self._terminal.step("Who may say yes")
        settings, token = chat.settle(self._terminal)
        if settings is None or token is None:
            return
        self._secrets.matrix(token)
        self._book.talk(settings)

    def _people(self, settings: rulebook.Chat, token: str) -> None:
        people = ", ".join(sorted(settings.residents))
        self._terminal.tell(f"These people may say yes: {people}.")
        if self._terminal.yes("Keep that?"):
            return
        self._book.talk(chat.others(self._terminal, settings, token))

    def _network_now(self) -> str:
        fresh = zigbee.save(self._hub)
        if self._network.exists() and not zigbee.same(
            fresh, self._safe.read(self._network)
        ):
            raise Stop(
                f"the stick runs another network than {self._network}. I do not "
                "overwrite it: run make home-restore to bring it back, or move the "
                "file away if you want to keep the new network"
            )
        return fresh

    def _keep_network(self) -> None:
        self._safe.write(self._network, self._network_now())
        self._terminal.tell(
            f"Your Zigbee network is saved, encrypted, in {self._network}.",
            "Copy your live inventory to a second place, for example a USB disk.",
        )

    def _alarms(self) -> None:
        self._terminal.step("Alarms")
        units = self._hub.ask("walle_home/units")
        watching = [unit for unit in units if dangers(unit["readings"])]
        states = self._hub.rest("GET", "/api/states", None)
        sirens = [s["entity_id"] for s in states if s["entity_id"].startswith("siren.")]
        self._terminal.tell(
            f"{len(watching)} sensor(s) for smoke, gas or water, {len(sirens)} siren(s)."
        )
        if not sirens:
            self._terminal.tell(
                "WITHOUT A SIREN I CANNOT MAKE NOISE. Only the detectors beep. Pair one."
            )
        elif self._terminal.yes("May the sirens ring for 2 seconds now? It is loud."):
            self._ring(sirens)
            if not self._terminal.yes("Did every siren ring?"):
                self._terminal.tell("Check its battery and pair it again.")
        self._greet()

    def _greet(self) -> None:
        while (settings := self._book.open().chat) is not None:
            again = chat.greet(
                self._terminal, self._hub, settings.homeserver, self._ways
            )
            if not again or not self._terminal.yes("Shall we set up the chat again?"):
                return
            self._chat()
            self._save()
            time.sleep(SETTLE_SECONDS)

    def _ring(self, sirens: list[str]) -> None:
        for action in ("on", "off"):
            for siren in sirens:
                try:
                    self._hub.switch(siren, action)
                except HubError as err:
                    self._terminal.tell(f"{siren} did not go {action}: {err}")
            time.sleep(2)

    def _next_stage(self) -> None:
        self._terminal.step("What walle may switch")
        policy = self._book.open()
        kinds = {unit["kind"] for unit in self._hub.ask("walle_home/units")}
        for stage, kind in (("lamps", LAMP), ("sockets", SOCKET)):
            if policy.stages[stage]:
                self._terminal.tell(f"walle may use the {stage}, each by its rule.")
                continue
            question = f"May walle use the {stage} from now on?"
            if kind not in kinds and stage == "sockets":
                self._terminal.tell("There are no sockets yet.")
                break
            if kind not in kinds:
                question = "There are no lamps yet. May walle use later ones, each by its rule?"
            if not self._terminal.yes(question):
                break
            self._book.stage(stage)
            self._hub.save("policy.yml", self._book.text)

    def restore(self) -> None:
        self.sign_in()
        zigbee.restore(self._hub, PORT, self._safe.read(self._network))
        self._keep_network()
        self._terminal.tell("The new stick runs your old network. Try a lamp.")
