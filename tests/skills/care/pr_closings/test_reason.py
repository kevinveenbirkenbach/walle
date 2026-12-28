import contextlib
import io
import json
import unittest
import urllib.error

import close_reason
import pr_watch

URL = "https://github.com/o/r/pull/7"
PULL, ISSUE = "/repos/o/r/pulls/7", "/repos/o/r/issues/7"


def said(login, role, at, **changes):
    row = {
        "event": "commented", "user": {"login": login}, "author_association": role,
        "created_at": at, "html_url": f"{URL}#{at}", "body": "text",
    }
    return row | changes


def closed(login):
    return {"event": "closed", "actor": {"login": login}}


def mentioned(address):
    return {"event": "cross-referenced", "source": {"issue": {"html_url": address}}}


class ReasonTest(unittest.TestCase):
    def setUp(self):
        self.pull = {"state": "closed", "merged": False, "closed_at": "5", "user": {"login": "walle"}}
        self.timeline = [closed("operator")]
        self.inline = []
        self.asked = []

    def get(self, path):
        name, _, query = path.partition("?")
        self.asked.append(name)
        if name == PULL:
            return self.pull
        rows = {f"{ISSUE}/timeline": self.timeline, f"{PULL}/comments": self.inline}[name]
        start = (int(query.rpartition("=")[2]) - 1) * pr_watch.PAGE_SIZE
        return rows[start:start + pr_watch.PAGE_SIZE]

    def facts(self):
        return close_reason.evidence(self.get, URL)

    def links(self):
        return [each["link"] for each in self.facts()["statements"]]

    def test_merged_or_open_again_needs_no_reason(self):
        for changes in ({"merged": True}, {"state": "open"}):
            with self.subTest(changes):
                self.setUp()
                self.pull |= changes
                self.assertNotIn("reason", self.facts())
                self.assertEqual(self.asked, [PULL])

    def test_without_a_word_of_a_maintainer_the_reason_is_unknown(self):
        self.timeline += [said("stranger", "NONE", "1", body="rejected"), said("walle", "CONTRIBUTOR", "2")]
        facts = self.facts()
        self.assertEqual((facts["reason"], facts["statements"], facts["comments_of_strangers"]), ("unknown", [], 1))
        self.assertEqual((facts["closed_by"], facts["closed_by_author"]), ("operator", False))

    def test_comments_reviews_and_line_comments_of_maintainers_are_linked_in_order(self):
        review = {"event": "reviewed", "state": "changes_requested", "submitted_at": "2", "body": None}
        self.timeline += [said("operator", "OWNER", "3"), said("member", "MEMBER", "2", **review)]
        self.inline = [said("helper", "COLLABORATOR", "1")]
        self.assertEqual(self.links(), [f"{URL}#1", f"{URL}#2", f"{URL}#3"])

    def test_an_empty_approval_says_nothing(self):
        approval = {"event": "reviewed", "state": "approved", "submitted_at": "1", "body": ""}
        self.timeline.append(said("operator", "OWNER", "1", **approval))
        self.assertEqual(self.facts()["reason"], "unknown")

    def test_the_author_is_heard_only_when_he_closed_it_himself(self):
        self.timeline.append(said("walle", "OWNER", "1"))
        self.assertEqual(self.links(), [])
        self.timeline.append(closed("walle"))
        self.assertEqual(self.links(), [f"{URL}#1"])

    def test_the_last_statements_are_read_beyond_the_first_page(self):
        times = [f"{number:04}" for number in range(pr_watch.PAGE_SIZE + 1)]
        self.timeline += [said("operator", "OWNER", time) for time in times]
        self.assertEqual(self.links(), [f"{URL}#{time}" for time in times[-close_reason.SHOWN:]])
        self.assertEqual(self.facts()["earlier_statements"], len(times) - close_reason.SHOWN)

    def test_only_pages_of_the_same_repository_are_references(self):
        near = "https://github.com/o/r/pull/8"
        self.timeline += [mentioned(near), mentioned("https://github.com/x/y/pull/1"), mentioned(near)]
        self.assertEqual(self.facts()["references"], [near])
        self.assertEqual(self.facts()["reason"], "unknown")

    def test_a_deleted_account_is_no_error(self):
        self.timeline = [{"event": "closed", "actor": None}, said("gone", "NONE", "1", user=None)]
        self.assertEqual(self.facts()["comments_of_strangers"], 1)

    def test_the_command_prints_the_facts(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            close_reason.main([URL], self.get)
        self.assertEqual(json.loads(out.getvalue()), self.facts())

    def test_an_answer_that_fails_leaves_the_reason_unknown(self):
        def refuse(path):
            raise urllib.error.HTTPError(path, 403, "refused", {}, None)

        with self.assertRaisesRegex(SystemExit, "unknown"):
            close_reason.main([URL], refuse)

    def test_another_address_is_refused(self):
        with self.assertRaises(SystemExit):
            close_reason.main(["https://example.org/o/r/pull/7"], self.get)
        self.assertEqual(self.asked, [])
