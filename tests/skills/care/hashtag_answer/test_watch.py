import contextlib
import io
import json

from unittest.mock import patch

import hashtag_watch
import observations

from ._support import HOUR, NOW, WATCH, LedgerCase, status

QUIET = json.dumps({"wakeAgent": False}) + "\n"
SETTINGS = """
enabled = {enabled}
publish = false
model = "m"
private_words = "{words}"
[limits]
max_wait_hours = 24
per_hour = 1
reorder_above = 6
[[watch]]
tag = "{tag}"
action = "gallery"
needs_mention = true
every_minutes = 10
"""


class WatchTest(LedgerCase):
    def look(self, *found, **changes):
        self.read.return_value = list(found)
        self.ask.side_effect = OSError
        return self.run_step("watch", NOW, **changes)

    def authors(self):
        return sorted(entry["author"] for entry in self.state()["items"].values())

    def main(self, enabled, tag):
        path = self.words.with_name("settings.toml")
        path.write_text(SETTINGS.format(enabled=enabled, tag=tag, words=self.words))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = hashtag_watch.main(["watch"], path, self.home)
        return code, output.getvalue()

    def test_an_idle_run_costs_one_request_and_no_token(self):
        self.assertEqual(self.main("true", "AskWalle"), (0, QUIET))
        self.assertEqual((self.read.call_count, self.ask.call_count), (1, 0))

    def test_switched_off_it_does_nothing_at_all(self):
        self.assertEqual(self.main("false", ""), (0, QUIET))
        self.read.assert_not_called()
        self.assertFalse(self.home.exists())

    def test_disabled_watch_only_cleans_expired_data(self):
        self.look(status(1, "Why rain?"))
        with patch.object(hashtag_watch.time, "time", return_value=NOW + 73 * HOUR):
            self.main("false", "")
        self.assertFalse(self.state()["items"])
        self.assertEqual(self.read.call_count, 1)

    def test_switched_on_without_a_hashtag_it_stops(self):
        with self.assertRaises(SystemExit):
            self.main("true", "")

    def test_the_settings_of_the_skill_name_known_actions_and_all_limits(self):
        shipped = hashtag_watch.read(hashtag_watch.SKILL / "settings.toml")
        self.assertEqual(set(shipped), set(self.settings()))
        self.assertEqual(set(shipped["limits"]), set(self.settings()["limits"]))
        for watch in shipped["watch"]:
            self.assertEqual(set(watch), set(WATCH))
            self.assertIn(watch["action"], hashtag_watch.ACTIONS)

    def test_only_public_posts_of_people_that_name_walle_count(self):
        self.look(
            status(1, "How?"), status(2, "How?", visibility="unlisted"), status(3, "How?", reblog={"id": "9"}),
            status(4, "How?", account={"acct": "robot@a.test", "bot": True}), status(5, "How?", account={"acct": "walle", "bot": False}),
            status(6, "How?", mentions=[]), status(7, "How?", tags=[{"name": "other"}]),
        )
        self.assertEqual(self.authors(), ["p1@a.test"])

    def test_the_same_post_counts_once(self):
        self.look(status(1, "How?"), status(1, "How?"))
        self.run_step("watch", NOW + 600)
        self.assertEqual((self.authors(), self.state()["days"]["2026-12-27"]["questions"]), (["p1@a.test"], 1))

    def test_it_looks_again_only_after_the_interval_and_reads_on_from_there(self):
        self.look()
        self.run_step("watch", NOW + 300)
        self.assertEqual(self.read.call_count, 1)
        self.run_step("watch", NOW + 600)
        self.assertEqual(self.read.call_count, 2)
        self.assertIn(f"min_id={observations.id_at(NOW - observations.OVERLAP)}", self.read.call_args.args[0])

    def test_more_posts_than_one_run_reads_are_read_later(self):
        pages = [[status(page * 40 + number, "How?") for number in range(40)] for page in range(4)]
        self.read.side_effect = [*pages[:3], pages[3][:5]]
        self.ask.side_effect = OSError
        self.run_step("watch", NOW)
        self.assertEqual(self.state()["read"]["askwalle"]["resume"], "119")
        self.run_step("watch", NOW + 600)
        self.assertIn("min_id=119", self.read.call_args.args[0])
        self.assertEqual(self.state()["read"]["askwalle"]["resume"], "")

    def test_the_question_is_without_accounts_and_without_the_hashtag(self):
        other = '<a href="https://a.test/tags/rain" class="mention hashtag">#<span>Rain</span></a>'
        text = observations.question(status(1, f"How does {other} form?")["content"], "AskWalle")
        self.assertEqual(text, "How does Rain form?")

    def test_an_unreadable_server_is_told_once_a_day(self):
        self.read.side_effect = OSError
        self.assertEqual(len(self.run_step("watch", NOW)), 1)
        self.assertEqual(self.run_step("watch", NOW + 600), [])
        self.assertEqual(len(self.run_step("watch", NOW + 25 * HOUR)), 1)

    def test_a_report_gives_a_link_and_no_word_of_the_stranger(self):
        lines = self.look(status(7, "zebra?"), watch=[WATCH | {"action": "report", "needs_mention": False}])
        self.assertEqual(lines, ["#AskWalle: https://microblog.veen.world/web/statuses/7"])
        self.assertEqual(self.state()["items"], {})

    def test_advertising_gets_no_answer(self):
        self.look(status(1, "Buy now, casino!"))
        self.assertEqual((self.state()["items"], self.state()["days"]["2026-12-27"]["dropped"]), ({}, 1))

    def test_bad_post_does_not_hide_its_neighbours(self):
        self.look(status(1, "How?"), status(2, "How?", created_at="bad"), status(3, "How?"))
        self.assertEqual(self.authors(), ["p1@a.test", "p3@a.test"])

    def test_report_counts_omitted_links(self):
        lines = self.look(*(status(i, "How?") for i in range(8)), watch=[WATCH | {"action": "report"}])
        self.assertEqual(len(lines), 6)
        self.assertIn("3 weitere", lines[-1])
