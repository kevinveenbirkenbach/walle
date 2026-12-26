import json
import os
import shutil
import tempfile
import threading
import time
import tomllib
from datetime import datetime
from pathlib import Path
from unittest import TestCase, mock

from scripts.household.voice import config, state
from scripts.household.voice.listener import Listener, Senses
from scripts.household.voice.panel import Button, Display, Light
from scripts.household.voice.services import Brain, Gateway, Household
from scripts.household.voice.sound.microphone import Microphone
from scripts.household.voice.sound.mouth import Mouth
from scripts.household.voice.sound.speaker import Speaker
from scripts.household.voice.turn import Tools
from tests.household.voice._service import StandIn

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parents[2] / "scripts/household/voice/box/voice.toml.example"
CAMERA = "Coolpo Pana Audio"
PATIENCE = 5.0
WAKE, MUTE, SPEECH, WORD = b"\x01\x00", b"\x02\x00", b"\x03\x00", b"\x04\x00"
QUESTION = "silence*3 wake*2 speech*8 silence*14"


class Marks:
    behind = 0.08

    def __init__(self):
        self.forget()

    def forget(self):
        self.last = b""
        self.known = {WAKE: "wake", MUTE: "mute"}

    def follow(self, _sound):
        """
        Returns:
            Nothing yet: his name was said, so from now on "mute" alone (WORD) is enough, but no second wake phrase counts.
        """
        self.known = {MUTE: "mute", WORD: "mute"}
        return ""

    def feed(self, frame):
        mark, before = frame[:2], self.last
        self.last = mark
        return self.known.get(mark, "") if mark != before else ""


def speech(frame):
    return frame[:2] == SPEECH


def toml(value):
    if isinstance(value, dict):
        return "{" + ", ".join(f"{name} = {toml(item)}" for name, item in value.items()) + "}"
    return json.dumps(value)


class Room(TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.path, ignore_errors=True)
        for name in ("run", "keep", "asound"):
            (self.path / name).mkdir()
        search = f"{HERE / 'fakes'}{os.pathsep}{os.environ['PATH']}"
        patched = mock.patch.dict(os.environ, {"PATH": search, "FAKE_ROOM": str(self.path)})
        patched.start()
        self.addCleanup(patched.stop)
        self.services = StandIn()
        self.addCleanup(self.services.close)
        (self.path / "header").write_text("Authorization: Bearer test\n")
        self.logs = []
        self.hour = 12
        self.settings = self.example()
        self.plug(2)

    def example(self):
        data = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))
        for name in ("speech", "agent"):
            data[name].update(url=self.services.url, header_file=str(self.path / "header"), timeout_seconds=5)
        data["orders"]["socket"] = str(self.path / "orders.sock")
        data["voice"]["de"].update(engine="gateway", model="german")
        data["screen"].update(command=["card"], seen=["test", "!", "-e", str(self.path / "dark")])
        return data

    def config(self):
        path = self.path / "voice.toml"
        path.write_text("".join(f"{name} = {toml(table)}\n" for name, table in self.settings.items()), encoding="utf-8")
        return config.load(path)

    def plug(self, card):
        microphone = self.path / "asound" / f"card{card}/pcm0c/sub0"
        microphone.mkdir(parents=True)
        (microphone / "status").write_text("closed\n")
        (self.path / f"pcmC{card}D0c").touch(0o660)
        lines = f" {card} [Audio          ]: USB-Audio - {CAMERA}\n                      Coolpo {CAMERA} at usb\n"
        (self.path / "asound/cards").write_text(" 0 [vc4hdmi0       ]: vc4-hdmi - vc4-hdmi-0\n" + lines)

    def unplug(self):
        (self.path / "asound/cards").write_text(" 0 [vc4hdmi0       ]: vc4-hdmi - vc4-hdmi-0\n")
        for card in (self.path / "asound").glob("card[0-9]*"):
            shutil.rmtree(card, ignore_errors=True)

    def start(self):
        settings = self.config()
        asound = self.path / "asound"
        gateway = Gateway(settings.speech)
        mouth = Mouth(gateway, Speaker(settings.sound.speaker, asound))
        board = state.Board(self.path / "run", state.now)
        board.recover()
        self.mute = state.Mute(board, self.path / "keep")
        self.mute.restore()
        household = Household(settings.orders.socket, time.monotonic)
        self.tools = Tools(settings, gateway, Brain(settings.agent), household, mouth, self.mute, self.logs.append, self.time)
        self.light = Light(settings.panel, settings.sound.microphone, asound)
        self.display = Display(settings.panel, settings.screen)
        self.senses = Senses(Microphone(settings.sound.microphone, asound, self.path), Marks(), lambda: speech, self.light, self.display)
        self.listener = Listener(self.senses, self.tools, board, time.monotonic)
        self.light.start()
        self.display.start()
        self.button = Button(settings.panel, self.mute.toggle, self.logs.append)
        self.button.start()
        self.ended = threading.Event()
        self.states = []
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.addCleanup(self.finish)

    def time(self, zone):
        return datetime(2026, 1, 31, self.hour, 0, tzinfo=zone)

    def _run(self):
        while not self.ended.is_set():
            self.listener.step()
            shown = self.shown()
            if not self.states or self.states[-1] != shown:
                self.states.append(shown)
        self.listener.close()

    def finish(self):
        self.ended.set()
        self.thread.join(5)
        self.button.end()
        self.light.end()
        self.display.end()
        self.display.join(5)
        self.button.join(5)

    def shown(self):
        try:
            return json.loads((self.path / "run/state.json").read_text())["state"]
        except OSError:
            return ""

    def sign(self, name):
        text = json.dumps({"state": name, "since": "2026-01-31T12:00:00Z", "by": "somebody"})
        (self.path / "run/new").write_text(text)
        (self.path / "run/new").rename(self.path / "run/state.json")
        return text

    def guest(self):
        return self.sign("guest")

    def lamp(self):
        path = self.path / "lamp"
        return path.read_text() if path.exists() else ""

    def device(self):
        found = [status.read_text().strip() for status in (self.path / "asound").glob("card*/pcm0c/sub0/status")]
        return found[0] if found else "closed"

    def say(self, words):
        fresh = self.path / "say.new"
        fresh.write_text(words)
        fresh.rename(self.path / "say")

    def played(self):
        path = self.path / "played"
        return path.stat().st_size if path.exists() else 0

    def cards(self):
        path = self.path / "cards"
        return path.read_text().splitlines() if path.exists() else []

    def until(self, true):
        start = time.monotonic()
        while not true():
            if time.monotonic() - start > PATIENCE:
                self.fail(f"nothing happened within {PATIENCE} s; state {self.shown()}, log {self.logs}")
            time.sleep(0.005)
        return time.monotonic() - start
