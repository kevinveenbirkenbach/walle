import contextlib
import email.message
import io
import json
import tempfile
import unittest
import urllib.request
import urllib.response
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import daily_topic
import free_picture
import pixelfed_api
import post_day

FRIDAY, SUNDAY = date(2026, 12, 25), date(2026, 12, 27)
LINK = "https://en.wikipedia.org/wiki/WorldWideWeb"
TOPICS = [{"text": "1990: the first web browser", "link": LINK}]


def commons(**changes):
    facts = {"licence": "CC BY 4.0", "mime": "image/jpeg", "text": "Ein Fenster.", **changes}
    meta = {"Artist": {"value": "<a>Nheyob</a>"}, "LicenseShortName": {"value": facts["licence"]}}
    info = {"mime": facts["mime"], "extmetadata": meta, "thumburl": "file", "descriptionshorturl": "https://commons/1"}
    answers = [{"image": {"title": "File:A.jpg", "description": {"text": facts["text"]}}},
               {"query": {"pages": [{"imageinfo": [info]}]}}]
    return patch.object(free_picture, "fetch", side_effect=[json.dumps(answer).encode() for answer in answers])


def answer(length, number):
    end = " " + post_day.thought.SIGNATURE
    return f"TOPIC {number}\n" + ("word " * 100)[: length - len(end)].strip().ljust(length - len(end), ".") + end


@contextlib.contextmanager
def space_feed():
    """
    Yields:
        The older and the newer picture of the feeds, and a client that posts, with a memory of its own.
    """
    older, newer = "https://esahubble.org/images/older/", "https://esahubble.org/images/newer/"
    feed = "".join(f'<item><title>N</title><link>{link}</link><enclosure url="{link}f.jpg"/></item>' for link in (newer, older))
    pages = lambda url: (feed if url.endswith("feed/") else '<div class="credit">ESA</div>').encode()
    client = Mock()
    client.publish.return_value = {"url": "posted"}
    with tempfile.TemporaryDirectory() as folder, patch.object(free_picture, "fetch", side_effect=pages):
        with patch.object(free_picture, "SHOWN", Path(folder) / "shown.json", create=True):
            yield older, newer, client


@contextlib.contextmanager
def internet(pages):
    """Args:
        pages: by address, the text of a page, or a tuple with the address it leads on to.

    Yields:
        The addresses that were asked for, in their order.
    """
    asked = []

    def answered(_handler, request):
        asked.append(request.full_url)
        page = pages[request.full_url]
        headers = email.message.Message()
        if isinstance(page, tuple):
            headers["Location"] = page[0]
        text = b"" if isinstance(page, tuple) else page.encode()
        response = urllib.response.addinfourl(io.BytesIO(text), headers, request.full_url, 302 if isinstance(page, tuple) else 200)
        response.msg = "stand-in"
        return response

    with patch.object(urllib.request.HTTPSHandler, "https_open", answered), patch.object(urllib.request.HTTPHandler, "http_open", answered), \
         patch.object(urllib.request, "getproxies", return_value={}):
        yield asked


class FetchTest(unittest.TestCase):
    first = "https://upload.wikimedia.org/a.jpg"

    def test_no_redirect_leads_out_of_the_list(self):
        for target in ("https://elsewhere.test/a.jpg", "http://upload.wikimedia.org/a.jpg", "https://upload.wikimedia.org.elsewhere.test/a.jpg"):
            with self.subTest(target), internet({self.first: (target,), target: "taken"}) as asked:
                with self.assertRaises(free_picture.NoPicture):
                    free_picture.fetch(self.first)
                self.assertEqual(asked, [self.first])

    def test_every_hop_is_checked_and_not_only_the_first(self):
        second, third = "https://thumb.wikimedia.org/a.jpg", "https://elsewhere.test/a.jpg"
        with internet({self.first: (second,), second: (third,), third: "taken"}) as asked, self.assertRaises(free_picture.NoPicture):
            free_picture.fetch(self.first)
        self.assertEqual(asked, [self.first, second])

    def test_a_redirect_within_the_list_brings_the_picture(self):
        second = "https://thumb.wikimedia.org/a.jpg"
        with internet({self.first: (second,), second: "picture"}):
            self.assertEqual(free_picture.fetch(self.first), b"picture")


class PictureTest(unittest.TestCase):
    def test_a_long_description_never_pushes_out_the_credit(self):
        with commons(text="Wort " * 300):
            text = free_picture.picture_of_the_day(FRIDAY)["text"]
        self.assertLessEqual(len(text), free_picture.LIMIT)
        for part in ("Nheyob, CC BY 4.0", "https://commons/1", "KI-Agent"):
            self.assertIn(part, text)

    def test_no_free_licence_or_no_photo_means_no_post(self):
        for wrong in ({"licence": "Fair use"}, {"mime": "video/webm"}):
            with self.subTest(wrong), commons(**wrong), self.assertRaises(free_picture.NoPicture):
                free_picture.picture_of_the_day(FRIDAY)

    def test_space_only_on_sunday_and_nothing_twice(self):
        client = Mock()
        self.assertTrue(free_picture.run("space", FRIDAY, client).startswith("skip"))
        client.recent.return_value = [{"content": "<p>https://commons/1</p>"}]
        with commons():
            self.assertTrue(free_picture.run("day", SUNDAY, client).startswith("skip"))
        client.publish.assert_not_called()

    def test_a_space_picture_stays_known_after_its_post_left_the_recent_ones(self):
        with space_feed() as (older, newer, client):
            client.recent.return_value = []
            free_picture.run("space", SUNDAY, client)
            client.recent.return_value = [{"content": "<p>another post</p>"}] * 20
            free_picture.run("space", SUNDAY + timedelta(days=21), client)
        posted = [next(link for link in (older, newer) if link in call.args[2]) for call in client.publish.call_args_list]
        self.assertEqual(posted, [newer, older])

    def test_a_space_picture_of_a_recent_post_is_learned_and_never_posted_again(self):
        with space_feed() as (_, newer, client):
            client.recent.return_value = [{"content": f'<p><a href="{newer}">{newer}</a></p>'}]
            free_picture.run("space", SUNDAY, client)
            client.recent.return_value = [{"content": "<p>another post</p>"}] * 20
            with self.assertRaises(free_picture.NoPicture):
                free_picture.run("space", SUNDAY + timedelta(days=21), client)
        client.publish.assert_called_once()

    def test_a_post_whose_history_cannot_be_saved_is_still_named(self):
        with space_feed() as (_, _, client), patch.object(free_picture, "SHOWN", free_picture.SHOWN / "no-folder" / "shown.json"):
            client.recent.return_value = []
            with contextlib.redirect_stdout(io.StringIO()) as said:
                address = free_picture.run("space", SUNDAY, client)
        self.assertEqual(address, "posted")
        self.assertIn("posted", said.getvalue())

    def test_other_hosts_are_refused(self):
        for url in ("http://esahubble.org/a", "https://example.org/a.jpg"):
            with self.subTest(url), self.assertRaises(free_picture.NoPicture):
                free_picture.fetch(url)

    def test_the_code_is_read_from_our_return_address_only(self):
        self.assertEqual(pixelfed_api.code_in(pixelfed_api.RETURN + "?code=abc"), "abc")
        self.assertIsNone(pixelfed_api.code_in("https://example.org/walle-scripts?code=abc"))


class DayTest(unittest.TestCase):
    def test_the_morning_prefers_a_un_day(self):
        page = ('views-field-title"> <span class="field-content"><a href="https://www.un.org/x">Day of X</a>'
                ' <span content="2021-12-27T00:00">')
        with patch.object(daily_topic, "fetch", return_value=page):
            found = daily_topic.topics(SUNDAY, 7)
        self.assertEqual(found["candidates"], [{"text": "UN day: Day of X", "link": "https://www.un.org/x"}])

    def test_the_link_comes_from_the_source(self):
        self.assertTrue(post_day.compose(answer(350, 1), TOPICS).endswith("\n\n" + LINK))

    def test_wrong_answers_are_refused(self):
        for wrong in (answer(401, 1), answer(200, 1), answer(350, 2), answer(350, 1)[8:],
                      answer(350, 1).replace("word", "@a", 1)):
            with self.subTest(wrong[:20]), self.assertRaises(ValueError):
                post_day.compose(wrong, TOPICS)

    def test_a_topic_is_posted_once(self):
        client = Mock()
        client.get.return_value = [{"content": f'<a href="{LINK}">'}]
        text = post_day.compose(answer(350, 1), TOPICS)
        self.assertTrue(post_day.publish(client, text, {"day": "2026-12-25", "kind": "history"}).startswith("skip"))
        client.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
