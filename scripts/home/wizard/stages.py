from __future__ import annotations

import time
from pathlib import Path

from ..walle_home.policy import CLOCK, LAMP, SOCKET
from . import chat, entries, lan, zigbee
from .book import Book, Safe, Secrets
from .hub import Hub
from .pairing import Pairing
from .terminal import Terminal

PORT = "/dev/zigbee"
ALARMS = {"smoke", "gas", "carbon_monoxide", "moisture"}


def _clock(terminal: Terminal, question: str) -> str:
    while not CLOCK.fullmatch(answer := terminal.text(question)):
        terminal.tell("Please type it like 22:00.")
    return answer


class Stages:
    def __init__(
        self, terminal: Terminal, hub: Hub, book: Book, safe: Safe, folder: Path
    ) -> None:
        """
        Args:
            terminal: asks the owner.
            hub: the connection to Home Assistant.
            book: the policy file.
            safe: encrypts the files of the live inventory.
            folder: the home folder of the live inventory.
        """
        self._terminal = terminal
        self._hub = hub
        self._book = book
        self._secrets = Secrets(safe, folder / "secrets.yml")
        self._safe = safe
        self._network = folder / "zigbee-network.json"

    def sign_in(self) -> None:
        self._terminal.step("Home Assistant")
        self._terminal.tell(
            "Sign in once as the owner of Home Assistant. I keep neither of them."
        )
        name = self._terminal.text("Name:")
        self._hub.login(name, self._terminal.secret("Password (not shown):"))
        entries.ensure(self._hub)

    def run(self) -> None:
        self.sign_in()
        if not self._book.exists:
            self._night()
        if self._book.open().chat is None:
            self._chat()
        self._hub.save("policy.yml", self._book.text)
        self._terminal.step("Zigbee")
        if not zigbee.ready(self._hub):
            self._terminal.tell("I set up the stick. This takes a minute.")
            zigbee.form(self._hub, PORT)
        count = Pairing(self._terminal, self._hub, self._book).run()
        if count or not self._network.exists():
            self._keep_network()
        self._terminal.step("Devices in your home network")
        if self._terminal.yes("Shall I look for devices that need no cloud?"):
            found = lan.usable(lan.look(), self._hub.integrations())
            lan.show(self._terminal, found)
        self._alarms()
        self._next_stage()

    def _night(self) -> None:
        self._terminal.step("Your night")
        self._terminal.tell("At night I warn of smoke, water and an open fridge only.")
        begin = _clock(self._terminal, "When does your night begin, like 22:00?")
        end = _clock(self._terminal, "When does it end, like 07:00?")
        self._book.begin({"from": begin, "to": end})

    def _chat(self) -> None:
        self._terminal.step("Who may say yes")
        settings, token = chat.settle(self._terminal)
        if settings is None or token is None:
            return
        self._book.talk(settings)
        self._secrets.matrix(token)
        self._hub.save("secrets.yml", self._secrets.for_home())

    def _keep_network(self) -> None:
        self._safe.write(self._network, zigbee.save(self._hub))
        self._terminal.tell(
            f"Your Zigbee network is saved, encrypted, in {self._network}.",
            "Copy your live inventory to a second place, for example a USB disk.",
        )

    def _alarms(self) -> None:
        self._terminal.step("Alarms")
        units = self._hub.ask("walle_home/units")
        watching = [unit for unit in units if ALARMS & unit["readings"].keys()]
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
            for siren in sirens:
                self._hub.switch(siren, "on")
            time.sleep(2)
            for siren in sirens:
                self._hub.switch(siren, "off")
            if not self._terminal.yes("Did every siren ring?"):
                self._terminal.tell("Check its battery and pair it again.")

    def _next_stage(self) -> None:
        self._terminal.step("What walle may switch")
        policy = self._book.open()
        kinds = {unit["kind"] for unit in self._hub.ask("walle_home/units")}
        for stage, kind in (("lamps", LAMP), ("sockets", SOCKET)):
            if policy.stages[stage]:
                self._terminal.tell(f"walle may use the {stage}, each by its rule.")
                continue
            if kind not in kinds:
                self._terminal.tell(f"There are no {stage} yet.")
                break
            if not self._terminal.yes(f"May walle use the {stage} from now on?"):
                break
            self._book.stage(stage)
            self._hub.save("policy.yml", self._book.text)

    def restore(self) -> None:
        self.sign_in()
        zigbee.restore(self._hub, PORT, self._safe.read(self._network))
        self._keep_network()
        self._terminal.tell("The new stick runs your old network. Try a lamp.")
