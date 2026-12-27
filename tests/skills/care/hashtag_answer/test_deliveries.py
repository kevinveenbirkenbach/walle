from unittest.mock import Mock, patch

import deliveries
import hashtag_watch
import mastodon_login
import pixelfed_api

from ._support import HOUR, NOW, LedgerCase, draw, question


class DeliveryTest(LedgerCase):
    def setUp(self):
        super().setUp()
        self.mastodon, self.pixelfed = Mock(), Mock()
        self.mastodon.get.return_value = {"visibility": "public"}
        self.pixelfed.recent.return_value = []
        self.pixelfed._send.return_value = {"id": "5"}
        self.pixelfed.post.return_value = {"url": "https://picture.veen.world/p/1"}
        self.swap(patch.object(mastodon_login, "connect", return_value=self.mastodon))
        self.swap(patch.object(pixelfed_api, "connect", return_value=self.pixelfed))

    def ready(self, number, **changes):
        entry = question(number, status="ready", kind="gallery", text="", closed=NOW) | changes
        folder = self.home / "drafts" / entry["id"]
        if entry["kind"] == "gallery":
            entry["visible"] = ["Title"]
            entry["cards"] = draw(folder, entry["id"], [{"alt": "a"}, {"alt": "b"}], "")
            (folder / "caption.txt").write_text("Title")
        self.put(entry)

    def post(self, now):
        return self.run_step("post", now, publish=True)

    def test_a_gallery_goes_out_once_with_keys_and_a_reply(self):
        self.ready(1)
        self.post(NOW)
        self.post(NOW + 600)
        path, key, body = self.pixelfed.post.call_args.args
        self.assertEqual((path, key, body["media_ids"]), ("v1/statuses", f"walle-gallery-question-{1:012x}", ["5", "5"]))
        path, key, body = self.mastodon.post.call_args.args
        self.assertEqual((key, body["in_reply_to_id"]), (f"walle-question-{1:012x}", "1"))
        self.assertTrue(body["status"].startswith("@p1@a.test "))
        self.assertTrue(body["status"].endswith("https://picture.veen.world/p/1"))
        self.assertEqual((self.pixelfed.post.call_count, self.mastodon.post.call_count), (1, 1))
        self.assertEqual(self.entry(1)["status"], "done")

    def test_one_answer_per_hour_and_apologies_beside_it(self):
        self.ready(1)
        self.ready(2, kind="refusal", closed=NOW + 1)
        self.ready(3, kind="apology")
        self.post(NOW + 1)
        self.assertEqual([self.entry(number)["status"] for number in (1, 2, 3)], ["done", "ready", "done"])
        self.post(NOW + HOUR)
        self.assertEqual(self.entry(2)["status"], "ready")
        self.post(NOW + 1 + HOUR)
        self.assertEqual(self.entry(2)["status"], "done")

    def test_a_dry_run_sends_nothing(self):
        self.ready(1)
        self.run_step("post", NOW)
        self.assertEqual(self.entry(1)["status"], "shown")
        self.post(NOW + 2 * HOUR)
        self.pixelfed.post.assert_not_called()
        self.mastodon.post.assert_not_called()

    def test_a_deleted_question_gets_no_answer(self):
        self.ready(1)
        self.mastodon.get.side_effect = mastodon_login.api.ApiError("v1/statuses/1 HTTP 404")
        self.post(NOW)
        self.assertEqual(self.entry(1)["status"], "withdrawn")
        self.pixelfed.post.assert_not_called()

    def test_a_failure_before_the_first_write_is_tried_again(self):
        self.ready(1)
        self.mastodon.get.side_effect = [OSError, {"visibility": "public"}]
        self.assertEqual(len(self.post(NOW)), 1)
        self.assertEqual(self.entry(1)["status"], "ready")
        self.post(NOW + 600)
        self.assertEqual(self.entry(1)["status"], "done")

    def test_a_reply_that_broke_off_is_never_sent_again(self):
        self.ready(1)
        self.mastodon.post.side_effect = OSError
        self.post(NOW)
        self.assertEqual((self.entry(1)["status"], self.entry(1)["step"]), ("sending", "reply"))
        self.assertEqual(len(self.post(NOW + 600)), 1)
        self.post(NOW + 1200)
        self.assertEqual((self.entry(1)["status"], self.mastodon.post.call_count), ("held", 1))

    def test_a_gallery_that_broke_off_is_looked_for(self):
        for number, content, wanted in ((1, f"Nr. {1:012x}", "done"), (2, "another", "held")):
            with self.subTest(wanted):
                self.ready(number)
                self.pixelfed.recent.return_value = []
                self.pixelfed.post.side_effect = OSError
                self.post(NOW + number * 2 * HOUR)
                self.pixelfed.recent.return_value = [{"content": content, "url": "https://picture.veen.world/p/1"}]
                calls = self.pixelfed.post.call_count
                self.post(NOW + number * 2 * HOUR + 600)
                self.assertEqual((self.entry(number)["status"], self.pixelfed.post.call_count), (wanted, calls))

    def test_every_template_fits_and_names_the_agent(self):
        texts = hashtag_watch.read(hashtag_watch.SKILL / "texts.toml")
        for language, spoken in texts.items():
            self.assertEqual(set(spoken), set(texts["en"]))
            for kind in ("gallery", "refusal", "apology"):
                entry = question(1, kind=kind, language=language, url="https://picture.veen.world/p/1")
                text = deliveries.reply(entry, texts)
                self.assertLessEqual(len(text), 300)
                self.assertRegex(text, "KI-Agent|AI agent|agent IA|agente de IA")

    def test_no_delivery_without_a_working_list(self):
        self.ready(1)
        self.words.write_text("  ")
        with self.assertRaises(SystemExit):
            self.post(NOW)
        self.words.unlink()
        with self.assertRaises((OSError, SystemExit)):
            self.post(NOW)
        self.pixelfed.post.assert_not_called()
        self.mastodon.post.assert_not_called()

    def test_recheck_the_account_and_card_before_upload(self):
        self.ready(1, author="zebrastein@a.test")
        self.post(NOW)
        self.ready(2)
        self.words.write_text("Title")
        self.post(NOW + HOUR)
        self.pixelfed.post.assert_not_called()
        self.mastodon.post.assert_not_called()

    def test_dry_draft_stays_private_after_switch(self):
        self.put(question(1))
        self.run_step("watch", NOW)
        self.post(NOW + 60)
        self.assertEqual(self.entry(1)["status"], "shown")
        self.pixelfed.post.assert_not_called()

    def test_late_apologies_use_the_send_time(self):
        self.ready(1, kind="apology", closed=NOW - 23 * HOUR)
        self.post(NOW)
        self.ready(2, kind="apology", author="p1@a.test", closed=NOW + 2 * HOUR)
        self.post(NOW + 2 * HOUR)
        self.assertEqual(self.mastodon.post.call_count, 1)
