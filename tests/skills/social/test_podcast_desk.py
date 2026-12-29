import argparse
import contextlib
import importlib.util
import io
import tempfile
import threading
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


class TwoAtOnceTest(unittest.TestCase):
    def test_two_acknowledgments_at_the_same_moment_are_both_kept(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        both = threading.Barrier(2, timeout=0.5)

        def acknowledge(state, name, url, day):
            with contextlib.suppress(threading.BrokenBarrierError):
                both.wait()
            state["episodes"][name].update(url=url, published=day)

        def asked(_words):
            name = threading.current_thread().name
            return argparse.Namespace(command="published", name=name, url=f"video-{name}")

        with (
            patch.object(MODULE, "STATE", Path(folder.name) / "queue.json"),
            patch.object(MODULE, "published", acknowledge),
            patch.object(MODULE, "parse", asked),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            MODULE.save(queue(2))
            threads = [threading.Thread(target=MODULE.main, name=name) for name in ("0", "1")]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(10)
            kept = MODULE.load()["episodes"]
        self.assertEqual([kept[name]["url"] for name in ("0", "1")], ["video-0", "video-1"])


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
        video = {"uuid": "u", "publishedAt": "2026-12-26T09:00:00.000Z", "name": "T | Folge 1", "channel": {"name": MODULE.CHANNEL}, "privacy": {"id": 3}, "state": {"id": 1}}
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

    def uploaded(self, state, name, titles):
        videos = {uuid: {"uuid": uuid, "publishedAt": "2026-12-26T09:00:00.000Z", "name": title, "channel": {"name": MODULE.CHANNEL}, "privacy": {"id": 1}, "state": {"id": 1}, "language": {"id": "de"}} for uuid, title in titles.items()}
        others = lambda skip="": [video["name"] for uuid, video in videos.items() if uuid != skip]
        with patch.object(MODULE, "fetch", side_effect=lambda path: videos[path.rsplit("/", 1)[-1]]), patch.object(MODULE, "channel_titles", side_effect=others):
            MODULE.published(state, name, f"https://video.veen.world/w/{name}", DAY)

    def test_two_uploads_before_the_first_is_noted_can_both_be_noted(self):
        state = queue(2)
        titles = {"0": "A | Folge 1", "1": "B | Folge 2"}
        self.uploaded(state, "0", titles)
        self.uploaded(state, "1", titles)
        self.assertEqual([state["episodes"][name]["published"] for name in ("0", "1")], [DAY, DAY])

    def test_a_video_is_noted_for_one_episode_only(self):
        state = queue(2)
        titles = {"0": "A | Folge 1"}
        self.uploaded(state, "0", titles)
        state["episodes"]["0"]["url"] = "https://video.veen.world/videos/watch/1"
        with self.assertRaisesRegex(MODULE.Refused, "another episode"):
            self.uploaded(state, "1", {"1": "B | Folge 1"})

    def test_the_other_address_of_a_noted_video_and_an_older_video_are_refused(self):
        state = queue(2)
        state["episodes"]["0"]["url"] = "https://video.veen.world/w/short"
        video = {"uuid": "1", "shortUUID": "short", "publishedAt": "2026-12-26T09:00:00.000Z", "name": "B | Folge 1", "channel": {"name": MODULE.CHANNEL}, "privacy": {"id": 1}, "state": {"id": 1}, "language": {"id": "de"}}
        with patch.object(MODULE, "fetch", return_value=video), patch.object(MODULE, "channel_titles", return_value=[]):
            with self.assertRaisesRegex(MODULE.Refused, "another episode"):
                MODULE.published(state, "1", "https://video.veen.world/videos/watch/1", DAY)
            video.update(shortUUID="other", uuid="2", publishedAt="2026-12-01T09:00:00.000Z")
            with self.assertRaisesRegex(MODULE.Refused, "before this episode was recorded"):
                MODULE.published(state, "1", "https://video.veen.world/videos/watch/2", DAY)
            self.assertEqual(state["episodes"]["1"]["url"], "")
            video.update(publishedAt="2026-12-24T23:30:00.000Z")
            MODULE.published(state, "1", "https://video.veen.world/videos/watch/2", DAY)
        self.assertEqual(state["episodes"]["1"]["published"], DAY)

    def test_an_old_entry_gets_its_language_by_command(self):
        state = queue(1)
        del state["episodes"]["0"]["language"]
        with self.assertRaises(MODULE.Refused):
            MODULE.run(MODULE.parse(["language", "0", "German"]), state, DAY)
        with patch.object(MODULE, "save"):
            self.assertEqual(MODULE.run(MODULE.parse(["language", "0", "de"]), state, DAY), "ok")
        self.assertIn("Aufgenommen am", MODULE.describe(state["episodes"]["0"]))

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

    def test_only_the_person_who_was_asked_answers(self):
        replies = [{"account": {"id": who, "acct": who}, "content": who} for who in ("7", "8")]
        answers = {"v1/statuses/9/context": {"descendants": replies}, "v1/statuses/9": {"mentions": [{"id": "7"}]}}
        client = Mock()
        client.get.side_effect = answers.get
        state = queue(1)
        state["requests"].append({"address": "a@example.org", "episode": "0", "day": DAY, "status": "9"})
        self.assertEqual(MODULE.answers(client, state, "0"), [{"from": "7", "html": "7"}])

    def test_somebody_else_answers_nothing_and_is_never_written_to(self):
        guest = {"id": "7", "acct": "a@example.org", "bot": False, "note": ""}
        replies = [{"account": {"id": who, "acct": who}, "content": who} for who in ("7", "8")]
        pages = {
            "v1/accounts/lookup": guest,
            "v1/statuses/9/context": {"descendants": replies},
            "v1/statuses/9": {"mentions": [{"id": "7"}, {"id": "8"}]},
        }
        client = Mock()
        client.get.side_effect = lambda path, **_words: pages[path]
        client.post.return_value = {"id": "9"}
        state = queue(1)
        with public(10), patch.object(MODULE, "save"):
            with self.assertRaisesRegex(MODULE.Refused, "without @"):
                MODULE.ask(client, state, "0", "a@example.org", "Was sagst du zu @b@example.org?")
            client.post.assert_not_called()
            self.assertEqual(state["requests"], [])
            MODULE.ask(client, state, "0", "a@example.org", "Was sagst du dazu?")
        self.assertEqual(MODULE.answers(client, state, "0"), [{"from": "7", "html": "7"}])

    def test_an_account_that_wants_no_bots_is_left_alone(self):
        client = Mock()
        client.get.return_value = {"id": "7", "acct": "a@example.org", "bot": False, "note": "<p>#NoBot</p>"}
        with public(10), self.assertRaises(MODULE.Refused):
            MODULE.ask(client, queue(1), "0", "a@example.org", "?")
        client.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
