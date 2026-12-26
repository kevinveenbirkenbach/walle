import unittest
from unittest.mock import Mock, patch

import channels
import mail_reader
import triage

ME = "walle@a.test"


def mail(sender, subject, **changes):
    fields = {
        "id": subject, "from": [{"name": None, "email": sender}], "subject": subject, "preview": "zebra",
        "receivedAt": "2026-12-26T10:00:00Z", **dict.fromkeys(mail_reader.MACHINE_HEADERS),
    }
    return fields | changes


class MailboxTest(unittest.TestCase):
    def collect(self, mails):
        box = Mock(address=ME)
        box.recent.return_value = mails
        with patch.object(mail_reader, "connect", return_value=box):
            return list(mail_reader.collect())

    def test_own_mail_and_mail_without_a_sender_are_left_out(self):
        found = self.collect([mail(ME, "a"), mail("Ann@b.test", "b"), mail("x@b.test", "c", **{"from": None})])
        self.assertEqual([item.author for item in found], ["mail:ann@b.test"])

    def test_mass_senders_are_left_out_by_the_server(self):
        self.assertEqual(mail_reader.wanted("x")["conditions"], [
            {"after": "x"}, {"operator": "NOT", "conditions": [{"from": "notifications@github.com"}]},
        ])

    def test_machine_mail_is_marked(self):
        found = self.collect([
            mail("noreply@b.test", "a"), mail("x@b.test", "b", **{"header:List-Id:asRaw": " <list>"}), mail("ann@b.test", "c"),
        ])
        self.assertEqual([item.bot for item in found], [True, True, False])

    def test_a_forged_operator_stays_a_stranger_and_no_text_is_kept(self):
        for subject, status in (("Hallo", "answer"), ("Das Passwort", "flagged")):
            found = self.collect([mail(triage.RULES["people"]["operator"][0], subject)])[0]
            entry = triage.sort_in(vars(found), [found.author[5:]])
            self.assertEqual((entry["trust"], entry["status"], entry["text"], entry["draft"]), ("stranger", status, "", ""))


class PatienceTest(unittest.TestCase):
    def test_a_hanging_request_is_asked_again_and_the_last_error_is_told(self):
        error = mail_reader.api.sso_core.LoginError("slow")
        self.assertEqual(mail_reader.patiently(Mock(side_effect=[error, error, "ok"])), "ok")
        ask = Mock(side_effect=error)
        with self.assertRaises(mail_reader.api.sso_core.LoginError):
            mail_reader.patiently(ask)
        self.assertEqual(ask.call_count, mail_reader.TRIES)


class MentionTest(unittest.TestCase):
    def test_only_open_public_mentions_are_collected(self):
        def status(number, account, **changes):
            person = {"id": account, "acct": account, "bot": False}
            return {
                "id": number, "uri": number, "url": number, "account": person, "content": "Hi", "created_at": "x", "tags": [],
                "visibility": "public", "mentions": [], "in_reply_to_id": None, "in_reply_to_account_id": None, **changes,
            }

        client = Mock()
        notices = [{"status": status("1", "ann")}, {"status": status("2", "bob")}, {"status": status("3", "eve", visibility="direct")}]
        client.get.side_effect = [notices, {"descendants": [status("9", "me", in_reply_to_id="1")]}, {"descendants": []}]
        self.assertEqual([item.reply_to for item in channels.mastodon_mentions(client, "me")], ["2"])
