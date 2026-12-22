import os
import time

from walle_selfcare.config import secret
from walle_selfcare.pi import care, heat, network, sensors, words
from walle_selfcare.pi.box import RESTART, SOON, Box
from walle_selfcare.pi.commands import lost_signs
from walle_selfcare.pi.topics import Topics
from walle_selfcare.shell import CommandError, note, run

SWITCHED_OFF = "switched off"
ILL = "ill containers"
FAREWELL = 20
POWER_OFF = ["systemctl", "poweroff", "--check-inhibitors=no"]


class Watch:
    def __init__(self, place, config, store, now):
        """Args:
            place: holds etc, root, instance and project of this Pi.
            config: checked config of the Pi.
            store: the open value file.
            now: Unix time of this run.
        """
        self.config = config
        self.store = store
        self.now = now
        self.root = place.root
        self.token = secret(place.etc / "token")
        self.box = Box(place.instance, place.project)
        self.topics = Topics(store, config["message"], now)
        self.boot, self.up = sensors.boot(place.root)
        self.act = config["act"]
        self.containers = None
        self.asleep = []
        self.backup = None
        self.net = None

    def run(self):
        self.begin()
        self.feel()
        if self.act and self.step == heat.TOO_HOT:
            self.shut_down()
            return
        self.look()
        if self.containers is not None:
            self.rest()
            self.heal()
        self.listen()
        self.warn()
        self.keep()
        self.speak()
        self.show()

    def begin(self):
        if self.store.get("act") != self.act:
            self.store.put("care", {})
            self.store.put("lost", [])
            self.store.put("act", self.act)
        if self.store.get("boot") == self.boot:
            return
        self.store.add_boot(self.boot, self.now, sensors.resets(self.root))
        self.store.put("heat", heat.begin())
        self.store.put("care", {})
        self.store.put("lost", [])
        self.store.put("farewell", False)
        self.store.put("since", {})
        self.topics.forget(SWITCHED_OFF)
        self.store.put("boot", self.boot)

    def feel(self):
        self.values = sensors.read(self.root, self.config)
        before = self.store.get("heat")
        after = heat.advance(
            before, self.values["temperature"], self.up, self.config["heat"]
        )
        self.step = after["step"]
        if self.step > before["step"]:
            self.store.put("unload", True)
        self.store.put("heat", after)
        self.keep()

    def keep(self):
        row = {"at": self.now, "boot": self.boot, "up": self.up, "step": self.step}
        row |= self.values | {"net": self.net, "running": None, "ill": None}
        if self.containers is not None:
            row["running"] = len(self.names("running"))
            row["ill"] = len(self.ill())
        self.store.add(row)

    def look(self):
        try:
            self.containers = self.box.containers()
            self.asleep = self.names("paused")
        except CommandError as error:
            note(f"cannot see into the box: {error}")

    def backup_runs(self):
        """Returns:
            True while a backup runs or nobody can tell; asked once per run.
        """
        if self.backup is None:
            self.backup = self.box.backup_runs(self.config["backup"], self.containers)
        return self.backup

    def names(self, state):
        """Args:
            state: running, paused or exited.

        Returns:
            Names of the containers in that state.
        """
        return [item["name"] for item in self.containers if item["state"] == state]

    def ill(self):
        """Returns:
            Names of the containers that are unhealthy or fall over again and again.
        """
        return [c["name"] for c in self.containers if care.ailing(c)]

    def rest(self):
        rests = self.config["containers"]["pause"]
        ours = self.store.get("paused")
        if ours is None:
            ours = [name for name in self.names("paused") if name in rests]
        self.store.put("paused", ours)
        self.unload()
        if self.act and self.step >= heat.HOT and not self.backup_runs():
            self.pause(ours, [name for name in self.names("running") if name in rests])
        else:
            self.wake(ours)

    def unload(self):
        models = self.config["containers"]["models"]
        if not self.store.get("unload"):
            return
        due = self.act and self.step > heat.COOL and models in self.names("running")
        if not due or self.box.unload(models):
            self.store.put("unload", False)

    def pause(self, ours, names):
        """Args:
            ours: containers he paused himself; written down before each pause.
            names: containers to pause now.
        """
        for name in names:
            if name not in ours:
                ours.append(name)
                self.store.put("paused", ours)
            if self.box.docker("pause", name, SOON):
                self.asleep.append(name)

    def wake(self, ours):
        """Args:
            ours: containers he paused himself; each is forgotten only once it runs again.
        """
        for name in list(ours):
            if name in self.asleep:
                if not self.box.docker("unpause", name, SOON):
                    continue
                self.asleep.remove(name)
            ours.remove(name)
            self.store.put("paused", ours)

    def heal(self):
        table = self.config["containers"]
        known = self.store.get("care")
        records, due, lost = care.plan(known, self.containers, self.up, table)
        if due and self.step == heat.COOL and not self.backup_runs():
            records[due] = care.count(records[due], self.up, table)
            self.store.put("care", records)
            if self.act:
                self.box.docker("restart", due, RESTART)
        self.store.put("care", records)
        told = [name for name in self.store.get("lost") if name in lost]
        if set(lost) - set(told):
            self.topics.tell(ILL, False, "")
        text = words.ill(lost, len(table["waits"]), self.act)
        if self.topics.tell(ILL, bool(lost), text):
            told = lost
        self.store.put("lost", told)

    def lasts(self, topic, holds, minutes):
        """Args:
            topic: name of the trouble.
            holds: True when it is there now.
            minutes: how long it must be there.

        Returns:
            True once it was there in every run for that long.
        """
        since = self.store.get("since")
        if not holds:
            since.pop(topic, None)
        else:
            since.setdefault(topic, self.up)
        self.store.put("since", since)
        return holds and round((self.up - since[topic]) / 60) >= minutes

    def listen(self):
        table = self.config["network"]
        lost = lost_signs(self.store, self.boot)
        server = self.config["message"]["server"]
        self.net = network.verdict(self.root, table["peers"], lost, server)
        gone = self.net in (network.ROUTER, network.HOME, network.OUTSIDE)
        long = self.lasts("router", gone, table["minutes"])
        text = words.HOME if self.net == network.HOME else words.ROUTER
        self.topics.tell("router", long, text)
        if not gone:
            self.topics.drop("router")
        self.topics.tell("second machine", self.net == network.SECOND, words.SECOND)

    def warn(self):
        values = self.values
        fan, memory = self.config["fan"], self.config["memory"]
        degrees, free = values["temperature"], values["memory_free"]
        warm = degrees is not None and degrees >= fan["needed_from"]
        still = fan["fitted"] and warm and not values["fan"]
        low = free is not None and free < memory["low_percent"]
        full = values["disk_used"] is not None
        full = full and values["disk_used"] >= self.config["disk"]["full_percent"]
        bits = values["throttled"]
        tell = self.topics.tell
        blind = self.config["heat"]["too_hot_minutes"]
        tell("temperature", self.lasts("sensor", degrees is None, blind), words.NUMB)
        tell("fan", self.lasts("fan", still, fan["minutes"]), words.fan(degrees))
        tell(
            "voltage",
            bits is not None and bits & sensors.LOW_VOLTAGE > 0,
            words.VOLTAGE,
        )
        tell("memory", self.lasts("memory", low, memory["minutes"]), words.memory(free))
        tell("disk full", full, words.disk(values["disk_used"]))
        tell("disk ill", bool(values["disk_errors"]), words.DISK_ILL)
        tell("no values", self.store.spare, words.NO_VALUES)
        self.warn_heat()

    def warn_heat(self):
        for step in range(heat.WARM, heat.TOO_HOT + 1):
            topic = heat.NAMES[step]
            if step < self.step:
                self.topics.cover(topic)
                continue
            text = words.heat(step, self.values["temperature"], self.act, self.rested())
            self.topics.tell(topic, step == self.step, text)

    def rested(self):
        """Returns:
            Containers that rest now because of him.
        """
        return [name for name in self.ours() if name in self.asleep]

    def ours(self):
        """Returns:
            Containers he paused and must wake again.
        """
        ours = self.store.get("paused")
        return [] if ours is None else ours

    def speak(self):
        table = self.config["network"]
        if self.topics.deliver(self.token, table["ways"]) or not table["say"]:
            return
        said = self.store.get("said")
        quiet = self.config["message"]["quiet_minutes"] * 60
        if "router" not in self.topics.waiting():
            return
        fresh = said is not None and 0 <= self.now - said < quiet
        if not fresh and self.box.say(table["say"], self.topics.text("router")):
            self.store.put("said", self.now)

    def shut_down(self):
        self.store.add_goodbye(self.boot, self.now, "off", "heat")
        text = words.heat(self.step, self.values["temperature"], self.act, [])
        self.topics.tell(SWITCHED_OFF, True, text)
        self.topics.deliver(self.token, self.config["network"]["ways"])
        self.store.put("farewell", SWITCHED_OFF not in self.topics.waiting())
        self.box.grant(FAREWELL)
        self.look()
        if self.containers is not None:
            self.wake(self.ours())
        os.sync()
        run(POWER_OFF, SOON, "")

    def show(self):
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now))
        bits = self.values["throttled"]
        low = None if bits is None else bool(bits & sensors.LOW_VOLTAGE_NOW)
        values = {
            key: value for key, value in self.values.items() if key != "throttled"
        }
        values |= {
            "at": since,
            "step": heat.NAMES[self.step],
            "low_voltage": low,
            "ill": [] if self.containers is None else self.ill(),
            "resting": self.rested(),
            "network": self.net,
            "acts": self.act,
        }
        try:
            self.box.tell(self.step > heat.COOL, since, values)
        except CommandError as error:
            note(f"cannot show the values in the box: {error}")
