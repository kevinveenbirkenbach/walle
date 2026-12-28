import unittest
import urllib.error
import urllib.parse
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import channels
import github_threads

NOW = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
ME = "1"


def status(number, acct, **changes):
    account = {"id": ME if acct == "walle" else acct, "acct": acct, "bot": False}
    return {
        "id": number, "uri": f"https://a.test/{number}", "url": f"https://a.test/@x/{number}", "account": account,
        "content": "<p>Hallo</p>", "created_at": "2026-12-26T10:00:00Z", "visibility": "public", "tags": [],
        "mentions": [], "in_reply_to_id": None, "in_reply_to_account_id": None, "replies_count": 1, **changes,
    }


def post(login, body, **changes):
    return {
        "id": 5, "html_url": f"https://github.com/o/r/issues/1#{login}", "body": body,
        "user": {"login": login, "type": "User"}, "created_at": "2026-12-26T10:00:00Z", **changes,
    }


class FediverseTest(unittest.TestCase):
    def test_a_foreign_profile_cannot_pose_as_a_local_account(self):
        account = {"id": "9", "acct": "kevin@evil.test", "bot": False, "url": "https://microblog.veen.world/@kevin"}
        item = channels.status_item(channels.MASTODON, status("2", "x", account=account), "comment", True)
        self.assertEqual(item.author, "kevin@evil.test")
        self.assertEqual(channels.person("Kevin", "microblog.veen.world"), "kevin@microblog.veen.world")

    def test_only_open_replies_are_collected_and_nothing_is_sent(self):
        client = Mock()
        thread = [status("2", "ann@b.test"), status("3", "walle", in_reply_to_id="2"), status("4", "bob@b.test")]
        client.get.side_effect = [[status("1", "walle")], {"descendants": thread}]
        found = [item.reply_to for item in channels.mastodon_comments(client, ME)]
        self.assertEqual(found, ["3", "4"])
        client.post.assert_not_called()

    def test_direct_messages_leave_out_games_and_public_posts(self):
        game = status("7", "ann@b.test", mentions=[{"acct": "king@castling.club"}])
        last = status("9", "ann@b.test", visibility="direct")
        client = Mock()
        client.get.side_effect = [
            [{"last_status": game}, {"last_status": last}, {"last_status": None}],
            {"ancestors": [status("8", "bob@b.test")]},
        ]
        found = list(channels.mastodon_direct(client, ME))
        self.assertEqual([(item.reply_to, item.public) for item in found], [("9", False)])

    def test_a_like_on_pixelfed_is_no_message(self):
        client = Mock()
        client.account.return_value = {"id": ME}
        comment = status("6", "ann@b.test", in_reply_to_account_id=ME)
        tagged = status("8", "bob@b.test", tags=[{"name": "stromundseele"}])
        notices = [{"type": "follow"}, {"type": "favourite", "status": status("5", "walle")}, {"type": "x", "status": comment}]
        client.get.side_effect = [notices, [tagged]]
        with patch.object(channels.pixelfed_api, "connect", return_value=client):
            found = list(channels.pixelfed())
        self.assertEqual([(item.reply_to, item.own, item.tagged) for item in found], [("6", True, False), ("8", False, True)])

    def test_an_answered_comment_on_a_video_is_left_out(self):
        def node(number, name, children):
            comment = {
                "id": number, "url": f"https://v.test/{number}", "isDeleted": False, "text": "Hallo #StromUndSeele",
                "createdAt": "2026-12-26T10:00:00Z", "account": {"name": name, "host": "video.veen.world"},
            }
            return {"comment": comment, "children": children}

        answered = node(1, "ann", [node(2, "walle", [node(3, "bob", [])])])
        found = {item.reply_to: item.tagged for item in channels.peertube_thread(answered)}
        self.assertEqual(found, {"2": True, "3": True})


class GithubTest(unittest.TestCase):
    def collect(self, thread, comments, amount):
        with patch.object(github_threads, "THREADS_PER_RUN", amount), \
             patch.object(channels.comments, "read", side_effect=[{"items": [thread]}, comments]):
            return github_threads.collect("2026-12-26T00:00:00Z", NOW)

    def test_foreign_threads_count_only_when_they_name_walle(self):
        thread = post("ann", "An issue", comments_url="https://c.test", updated_at="2026-12-26T11:00:00Z")
        found, cursor = self.collect(thread, [post("bob", "Hello"), post("eve", "Look, @WalleDeDomo")], 2)
        self.assertEqual([item.author for item in found], ["eve@github.com"])
        self.assertEqual(cursor, "2026-12-26T11:50:00Z")

    def runs(self, amount, moved):
        """Args:
            amount: how many threads changed in the same second.
            moved: one number per run of two threads: how many change once more after it.

        Returns:
            The addresses each run read, and the last cursor.
        """
        second = "2026-12-26T11:00:00Z"
        threads = [post("wallededomo", "Mine", id=number, html_url=str(number), comments_url=f"https://c.test/{number}", updated_at=second) for number in range(amount)]

        def read(url):
            if "/search/" not in url:
                return []
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            since = query["q"][0].partition("updated:>=")[2]
            found = sorted((thread for thread in threads if thread["updated_at"] >= since), key=lambda thread: thread["updated_at"])
            return {"items": found[:int(query["per_page"][0])]}

        seen, cursor = [], second
        with patch.object(github_threads, "THREADS_PER_RUN", 2), patch.object(channels.comments, "read", side_effect=read):
            for number in moved:
                found, cursor = github_threads.collect(cursor, NOW)
                seen.append([item.key for item in found])
                for thread in threads[:number]:
                    thread["updated_at"] = "2026-12-26T11:30:00Z"
        return seen, cursor

    def test_more_threads_of_one_second_than_a_page_holds_are_all_read(self):
        seen, cursor = self.runs(5, [1, 0, 0, 0])
        self.assertEqual({key for keys in seen for key in keys}, set("01234"))
        self.assertEqual(sum(keys.count("0") for keys in seen), 2)
        self.assertEqual(cursor, "2026-12-26T11:50:00Z")

    def test_a_run_never_reads_more_than_its_share_when_many_change_again(self):
        seen, cursor = self.runs(8, [0, 0, 6, 0, 0, 0, 0, 0, 0])
        self.assertLessEqual(max(len(keys) for keys in seen), 2)
        self.assertEqual({key for keys in seen[3:] for key in keys}, set("01234567"))
        self.assertEqual(cursor, "2026-12-26T11:50:00Z")

    def test_threads_behind_the_first_page_of_github_are_read(self):
        second = "2026-12-26T11:00:00Z"
        threads = [{"id": number, "updated_at": second} for number in range(105)]

        def read(url):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            size = min(int(query["per_page"][0]), 100)
            start = size * (int(query["page"][0]) - 1) if "page" in query else 0
            return {"items": threads[start:start + size]}

        with patch.object(channels.comments, "read", side_effect=read):
            found, cursor = github_threads.pending(" ".join([second, *map(str, range(102))]))
        self.assertEqual(([thread["id"] for thread in found], cursor), ([102, 103, 104], ""))

    def test_a_second_with_more_threads_than_github_serves_does_not_stop_the_inbox(self):
        second, later = "2026-12-26T11:00:00Z", "2026-12-26T11:30:00Z"
        threads = [{"id": number, "updated_at": second} for number in range(1100)] + [{"id": 1100, "updated_at": later}]

        def read(url):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            size, page = int(query["per_page"][0]), int(query["page"][0])
            if size * page > 1000:
                raise urllib.error.HTTPError(url, 422, "Only the first 1000 search results are available", None, None)
            since = query["q"][0].partition("updated:>=")[2]
            return {"items": [thread for thread in threads if thread["updated_at"] >= since][size * (page - 1):size * page]}

        cursor, seen = " ".join([second, *map(str, range(994))]), []
        with patch.object(channels.comments, "read", side_effect=read):
            while cursor:
                found, cursor = github_threads.pending(cursor)
                seen += [thread["id"] for thread in found]
        self.assertEqual(seen, [*range(994, 1000), 1100])

    def test_a_full_page_goes_on_where_it_ended(self):
        thread = post("wallededomo", "Mine", comments_url="https://c.test", updated_at="2026-12-26T11:00:00Z")
        old = post("bob", "Old", created_at="2026-12-01T00:00:00Z")
        found, cursor = self.collect(thread, [old, post("ann", "Hello"), post("ghost", "Hi", user=None)], 1)
        self.assertEqual([item.author for item in found], ["wallededomo@github.com", "ann@github.com"])
        self.assertEqual(cursor, "2026-12-26T11:00:00Z")


if __name__ == "__main__":
    unittest.main()
