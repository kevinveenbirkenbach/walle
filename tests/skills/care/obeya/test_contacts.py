import unittest

from . import _support as bench
from ._support import HOUR, NOW, SECRET, Bench, contacts, said, traffic

SPAN = (NOW - 7 * 24 * HOUR, NOW)


class CountTest(Bench):
    def peers(self):
        return {peer.name: peer for peer in traffic.peers(self.settings["contacts"], SPAN)}

    def test_a_message_kept_twice_counts_once(self):
        self.assertEqual((NOW - HOUR,), self.peers()["Operator"].received.times)

    def test_only_the_operator_counts_as_the_operator(self):
        noise = [
            said("chat", "user", 100, "internal_notification"),
            said("guest", "user", 200, None),
            said("timer", "user", 300, None),
            said("run", "user", 400, None),
            said("helper", "user", 500, None),
        ]
        self.store([*noise, said("chat", "user", 600, "steer"), said("room", "user", 700, None)])
        peers = self.peers()
        self.assertEqual((NOW - 600,), peers["Operator"].received.times)
        self.assertEqual((NOW - 700,), peers["Gruppen"].received.times)

    def test_unreadable_source_is_not_zero(self):
        (self.top / "store.db").write_text("broken", encoding="utf-8")
        (self.top / "inbox.json").unlink()
        peers = self.peers()
        for name in ("Operator", "Gruppen", "GitHub"):
            self.assertEqual(contacts.UNREADABLE, peers[name].received.gap)
        self.assertEqual("", peers["Robots"].received.gap)

    def test_old_collection_is_unreadable(self):
        late = traffic.peers(self.settings["contacts"], (SPAN[0], NOW + 4 * HOUR))
        self.assertEqual(contacts.UNREADABLE, late[3].received.gap)


class PrivacyTest(Bench):
    def test_no_name_room_or_text_reaches_the_pictures(self):
        self.store([said("chat", "user", 60, None), said("guest", "user", 120, None), said("room", "user", 180, None)])
        for svg, _, _ in bench.build.pictures(self.settings, NOW).values():
            for private in (SECRET, "example.org", "!secret", "weiss alles"):
                self.assertNotIn(private.lower(), svg.lower())

    def test_unreadable_sources_leak_no_reason(self):
        self.settings["contacts"]["database"] = str(self.top / SECRET)
        self.settings["station"]["queue"] = str(self.top / SECRET)
        drawn = bench.build.pictures(self.settings, NOW)
        for svg, _, _ in drawn.values():
            self.assertNotIn(SECRET, svg)
            self.assertIn("nicht lesbar", bench.words(svg))


class DayTest(unittest.TestCase):
    def test_summary_starts_at_midnight_in_berlin(self):
        days = contacts.first_day(NOW)
        starts = {bench.timeline.clock(day, day) for day in days}
        self.assertEqual((7, {"00:00"}), (len(days), starts))
