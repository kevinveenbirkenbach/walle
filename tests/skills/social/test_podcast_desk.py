import importlib.util
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

FOLDER = "inner/skills/home/walle-media-render/walle-podcast-make/scripts"
PATH = Path(__file__).resolve().parents[3] / FOLDER / "podcast_desk.py"
SPEC = importlib.util.spec_from_file_location("podcast_desk", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

DAY = "2026-12-26"


def queue(count, topical=()):
    state = {"episodes": {}, "requests": []}
    for number in range(count):
        facts = {"title": f"Title {number}", "recorded": "2026-12-25", "guest": "Guest", "topical": number in topical}
        facts["language"] = "de"
        MODULE.add(state, str(number), facts)
        state["episodes"][str(number)]["file"] = "film.mp4"
    return state


def public(total):
    return patch.object(MODULE, "fetch", return_value={"total": total})


class QueueTest(unittest.TestCase):
    def test_missing_language_stops_legacy_entries_before_network_access(self):
        state = queue(1)
        item = state["episodes"]["0"]
        del item["language"]
        with self.assertRaisesRegex(MODULE.Refused, "set the guest language code"):
            MODULE.describe(item)
        with self.assertRaisesRegex(MODULE.Refused, "set the guest language code"):
            MODULE.ask(Mock(), state, "0", "guest", "question")
        with self.assertRaisesRegex(MODULE.Refused, "set the guest language code"):
            MODULE.published(state, "0", "video", DAY)

    def test_channel_includes_later_pages_and_skips_current_video(self):
        videos = [{"uuid": str(i), "name": f"Title {i}"} for i in range(101)]
        pages = [{"total": 101, "data": videos[:100]}, {"total": 101, "data": videos[100:]}]
        with patch.object(MODULE, "fetch", side_effect=pages) as fetch:
            self.assertEqual(MODULE.channel_titles("0"), [v["name"] for v in videos[1:]])
            self.assertIn("start=100", fetch.call_args.args[0])

    def test_one_episode_a_day(self):
        state = queue(3)
        self.assertEqual(MODULE.due(state, DAY), ["0"])
        state["episodes"]["0"].update(url="x", published=DAY)
        self.assertEqual(MODULE.due(state, DAY), [])
        self.assertEqual(MODULE.due(state, "2026-12-27"), ["1"])

    def test_a_full_queue_gives_two_and_fourteen_are_not_full(self):
        self.assertEqual(len(MODULE.due(queue(14), DAY)), 1)
        self.assertEqual(len(MODULE.due(queue(15), DAY)), 2)

    def test_a_topical_episode_does_not_wait(self):
        state = queue(3, topical=(2,))
        self.assertEqual(MODULE.due(state, DAY), ["2"])
        state["episodes"]["0"].update(url="x", published=DAY)
        self.assertEqual(MODULE.due(state, DAY), ["2"])

    def test_nothing_is_ready_without_consent(self):
        with self.assertRaises(MODULE.Refused):
            MODULE.ready(queue(1), "0", str(PATH), " ")

    def test_only_a_public_video_on_the_channel_counts(self):
        video = {"uuid": "u", "name": "T | Folge 1", "channel": {"name": MODULE.CHANNEL}, "privacy": {"id": 3}, "state": {"id": 1}}
        state = queue(1)
        with patch.object(MODULE, "fetch", return_value=video), patch.object(MODULE, "channel_titles", return_value=[]):
            with self.assertRaises(MODULE.Refused):
                MODULE.published(state, "0", "https://video.veen.world/w/abc", DAY)
            video["privacy"]["id"] = 1
            video["language"] = {"id": "en"}
            with self.assertRaises(MODULE.Refused):
                MODULE.published(state, "0", "https://video.veen.world/w/abc", DAY)
            video["language"] = {"id": "de"}
            MODULE.published(state, "0", "https://video.veen.world/w/abc", DAY)
        self.assertEqual(state["episodes"]["0"]["published"], DAY)

    def test_the_description_names_the_day_of_the_recording(self):
        self.assertIn("Aufgenommen am 25.12.2026", MODULE.describe(queue(1)["episodes"]["0"]))

    def test_guest_language_never_falls_back_to_german(self):
        item = queue(1)["episodes"]["0"]
        item["language"] = "ar"
        with self.assertRaises(MODULE.Refused):
            MODULE.describe(item)
        item["description"] = "حوار"
        self.assertEqual(MODULE.describe(item), "حوار")


class NumberTest(unittest.TestCase):
    def test_multilingual_sequence(self):
        MODULE.check_title("C | Strom und Seele, #3", ["A | Folge 1", "B | Episode 2"])

    def test_the_next_number_follows_the_public_episodes(self):
        self.assertEqual(MODULE.next_number([]), 1)
        self.assertEqual(MODULE.next_number(["B | Folge 2", "A | Folge 1"]), 3)

    def test_a_missing_double_or_skipped_number_stops(self):
        for titles in (["A"], ["A | Folge 2"], ["A | Folge 1", "B | Folge 1"]):
            with self.assertRaises(MODULE.Refused):
                MODULE.next_number(titles)

    def test_a_new_title_must_carry_the_next_number(self):
        MODULE.check_title("B | Folge 2", ["A | Folge 1"])
        for title in ("B", "B | Folge 1", "B | Folge 3"):
            with self.assertRaises(MODULE.Refused):
                MODULE.check_title(title, ["A | Folge 1"])


class RequestTest(unittest.TestCase):
    def test_nobody_is_asked_before_ten_episodes_are_public(self):
        state = queue(1)
        with public(9), self.assertRaises(MODULE.Refused):
            MODULE.reserve(state, "0", "a@example.org", DAY)
        self.assertEqual(state["requests"], [])

    def test_five_per_episode_and_everybody_only_once(self):
        state = queue(2)
        with public(10):
            for number in range(5):
                MODULE.reserve(state, "0", f"p{number}@example.org", DAY)
            for name, address in (("0", "new@example.org"), ("1", "@P0@example.org")):
                with self.assertRaises(MODULE.Refused):
                    MODULE.reserve(state, name, address, DAY)

    def test_the_request_is_private_and_says_that_an_ai_writes(self):
        client = Mock()
        client.get.return_value = {"id": "7", "acct": "a@example.org", "bot": False, "note": ""}
        client.post.return_value = {"id": "9"}
        state = queue(1)
        with public(10), patch.object(MODULE, "save"):
            MODULE.ask(client, state, "0", "a@example.org", "Was denkst du?")
        body = client.post.call_args.args[2]
        self.assertEqual(body["visibility"], "direct")
        self.assertIn("KI-Agent", body["status"])
        self.assertEqual(state["requests"][0]["status"], "9")

    def test_an_account_that_wants_no_bots_is_left_alone(self):
        client = Mock()
        client.get.return_value = {"id": "7", "acct": "a@example.org", "bot": False, "note": "<p>#NoBot</p>"}
        with public(10), self.assertRaises(MODULE.Refused):
            MODULE.ask(client, queue(1), "0", "a@example.org", "?")
        client.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
