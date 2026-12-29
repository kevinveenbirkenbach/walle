import base64
import hashlib
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

import cloud_page
import page
import peertube_page

from ._support import QueueCase

films = peertube_page.films
UUID = "00000000-0000-4000-8000-000000000001"
SOON, PAST = "2999-01-01T15:00:00Z", "2020-01-01T15:00:00Z"


def sent_by(code):
    sent = json.loads(code[code.rindex(")(") + 2 : -1])
    sent["data"] = b"" if sent["data"] is None else base64.b64decode(sent["data"])
    return sent


class Cloud:
    def __init__(self):
        self.files, self.shares, self.calls = {}, [], []

    def answer(self, status, body=b"", **more):
        return {"status": status, "body": base64.b64encode(body).decode(), "location": None, "range": None, **more}

    def __call__(self, code):
        sent = sent_by(code)
        self.calls.append(sent["method"])
        if sent["path"].startswith(cloud_page.SHARES):
            if sent["method"] == "POST":
                self.shares = [{"share_type": 0, "share_with": cloud_page.OPERATOR, "permissions": 1}]
            return self.answer(200, json.dumps({"ocs": {"data": self.shares}}).encode())
        return getattr(self, sent["method"].lower())(sent, unquote(sent["path"]).removeprefix(cloud_page.FILES))

    def move(self, sent, name):
        folder = name.removesuffix("/.file")
        parts = sorted(part for part in self.files if part.startswith(f"{folder}/"))
        target = unquote(sent["headers"]["Destination"]).removeprefix(cloud_page.ORIGIN + cloud_page.FILES)
        self.files[target] = b"".join(self.files.pop(part) for part in parts)
        return self.answer(201)

    def propfind(self, sent, name):
        if sent["headers"]["Depth"] == "1":
            rows = [f"<d:href>{part}</d:href><d:getcontentlength>{len(data)}<" for part, data in self.files.items() if part.startswith(f"{name}/")]
            return self.answer(207, "".join(rows).encode())
        if name not in self.files:
            return self.answer(404)
        return self.answer(207, f"<d:getcontentlength>{len(self.files[name])}</d:getcontentlength><oc:fileid>7</oc:fileid>".encode())

    def mkcol(self, _sent, name):
        self.files.setdefault(name, b"")
        return self.answer(201)

    def put(self, sent, name):
        self.files[name] = sent["data"]
        return self.answer(201)

    def get(self, sent, name):
        first, last = map(int, re.findall(r"\d+", sent["headers"]["Range"]))
        part = self.files[name][first : last + 1]
        if sent["digest"]:
            return {**self.answer(206), "body": hashlib.sha256(part).hexdigest()}
        return self.answer(206, part)


class CloudTest(QueueCase):
    def setUp(self):
        super().setUp()
        self.cloud = Cloud()

    def test_the_mark_comes_last_and_an_order_is_sent_once(self):
        order = self.home / "o"
        (order / "quelle/sub").mkdir(parents=True)
        (order / "quelle/sub/a b.js").write_bytes(b"x")
        (order / "SHA256SUMS").write_bytes(b"y")
        with self.assertRaises(page.PageError):
            cloud_page.send_order(self.cloud, str(order))
        self.cloud.files[cloud_page.ORDERS] = b""
        base = cloud_page.send_order(self.cloud, str(order))
        self.assertEqual(list(self.cloud.files)[-1], f"{base}/FERTIG")
        self.assertIn(f"{base}/quelle/sub/a b.js", self.cloud.files)
        before = self.cloud.calls.count("PUT")
        cloud_page.send_order(self.cloud, str(order))
        self.assertEqual(self.cloud.calls.count("PUT"), before)

    def test_another_file_in_the_cloud_is_never_replaced(self):
        letter = self.home / "l.md"
        letter.write_bytes(b"new")
        self.cloud.files[f"{cloud_page.MAILBOX}/l.md"] = b"old"
        with self.assertRaises(page.PageError):
            cloud_page.send_letter(self.cloud, str(letter))
        self.assertNotIn("PUT", self.cloud.calls)

    def test_a_large_file_goes_on_after_a_break(self):
        film, parts = self.home / "f.mp4", []
        film.write_bytes(b"0123456789")

        def in_time(_until):
            parts.append(1)
            if len(parts) == 4:
                raise page.Unfinished("later")

        with patch.object(cloud_page, "BLOCK", 4):
            with patch.object(page, "in_time", in_time), self.assertRaises(page.Unfinished):
                cloud_page.put(self.cloud, film, "f", 0)
            self.assertNotIn("f", self.cloud.files)
            cloud_page.put(self.cloud, film, "f", page.deadline())
            self.assertEqual((self.cloud.files["f"], self.cloud.calls.count("PUT")), (b"0123456789", 3))
            (self.home / "g.part").write_bytes(b"0123")
            cloud_page.get(self.cloud, "f", self.home / "g.x", page.deadline())
        self.assertEqual((self.home / "g.x").read_bytes(), b"0123456789")

    def test_a_result_is_fetched_only_when_it_is_complete(self):
        base = f"{cloud_page.RESULTS}/o"
        self.assertEqual(cloud_page.fetch_result(self.cloud, str(self.home / "o")), "pending")
        self.cloud.files |= {f"{base}/{name}": b"z" for name in ("SHA256SUMS", "protokoll.json", "bilder.mp4", "FERTIG")}
        self.assertEqual(cloud_page.fetch_result(self.cloud, str(self.home / "o")), "fetched")
        self.assertEqual((self.home / "o/bilder.mp4").read_bytes(), b"z")
        self.cloud.files[f"{base}/FEHLER.txt"] = b"no"
        self.assertEqual(cloud_page.fetch_result(self.cloud, str(self.home / "o")), "failed")

    def test_a_preview_is_for_the_operator_alone(self):
        film = self.home / "f.mp4"
        film.write_bytes(b"film")
        self.assertTrue(cloud_page.preview(self.cloud, str(film)).endswith("/f/7"))
        self.cloud.shares.append({"share_type": 3, "share_with": None, "permissions": 1})
        with self.assertRaises(page.PageError):
            cloud_page.preview(self.cloud, str(film))

    def test_a_signed_out_page_stops(self):
        with self.assertRaises(page.PageError):
            cloud_page.there(lambda code: {"status": 0, "body": ""}, "x")


class Tube:
    def __init__(self, sheet):
        self.sheet, self.videos, self.got = sheet, [], b""

    def answer(self, status, body=None, **more):
        coded = base64.b64encode(json.dumps(body).encode()).decode()
        return {"status": status, "body": coded, "location": None, "range": None, **more}

    def __call__(self, code):
        sent = sent_by(code)
        path = sent["path"].removeprefix(films.API)
        if path.startswith("users/me/videos"):
            return self.answer(200, {"data": self.videos, "total": len(self.videos)})
        if path == "users/me":
            return self.answer(200, {"username": "walle", "videoChannels": [{"id": 5, "name": "c"}]})
        if sent["method"] == "POST":
            self.form = dict(sent["form"]["fields"])
            return self.answer(201, location=f"//video.veen.world{films.START}?upload_id=1")
        if path.startswith("videos/upload-resumable"):
            self.got += sent["data"]
            if len(self.got) < 4:
                return self.answer(308)
            return self.answer(200, {"video": {"uuid": UUID}})
        if path.endswith("captions/de"):
            return self.answer(204)
        return self.answer(200, {"privacy": {"id": 3}, "name": self.sheet["fields"]["name"]})


class TubeTest(QueueCase):
    def setUp(self):
        super().setUp()
        for name in ("output", "captions", "cover"):
            (self.home / name).write_bytes(b"film")
        fields = {"name": "T", "privacy": 3, "waitTranscoding": True, "tags": ["a"], "scheduleUpdate[updateAt]": SOON}
        self.sheet = {"channel": "c", "language": "de", "fields": fields}
        self.sheet |= {name: str(self.home / name) for name in ("output", "captions", "cover")}
        self.kept = str(self.home / "uploads/a.json")
        self.job("a", title="T")
        self.note()
        self.tube = Tube(self.sheet)

    def note(self):
        (self.home / "queue.json").write_text(json.dumps(self.board), encoding="utf-8")

    def test_a_title_that_changed_since_the_sheet_was_read_starts_no_upload(self):
        peertube_page.boards.change(self.board, self.home, "a", {"title": "New"})
        self.note()
        with self.assertRaisesRegex(peertube_page.boards.Refused, "new `sheet`"):
            peertube_page.upload(self.tube, self.sheet, self.kept, 80)
        self.assertEqual((self.tube.got, Path(self.kept).exists()), (b"", False))
        self.sheet["fields"]["name"] = "New"
        self.assertEqual(peertube_page.upload(self.tube, self.sheet, self.kept, 80), [UUID, SOON])

    def test_an_upload_goes_on_and_ends_private(self):
        self.assertEqual(peertube_page.upload(self.tube, self.sheet, self.kept, 0), [])
        self.assertEqual(peertube_page.upload(self.tube, self.sheet, self.kept, 80), [UUID, SOON])
        self.assertEqual((self.tube.form["privacy"], self.tube.form["tags[0]"], self.tube.form["channelId"]), ("3", "a", "5"))
        self.assertEqual(self.tube.got, b"film")

    def test_an_upload_that_went_on_too_late_asks_for_a_new_day(self):
        self.assertEqual(peertube_page.upload(self.tube, self.sheet, self.kept, 0), [])
        memory = Path(self.kept)
        memory.write_text(json.dumps(json.loads(memory.read_text(encoding="utf-8")) | {"moment": PAST}), encoding="utf-8")
        with self.assertRaisesRegex(films.Problem, "new day"):
            peertube_page.upload(self.tube, self.sheet, self.kept, 80)
        self.assertEqual(self.tube.got, b"")
        self.assertEqual(peertube_page.upload(self.tube, self.sheet, self.kept, 80), [UUID, SOON])

    def test_a_film_is_not_sent_with_a_day_that_passed(self):
        self.sheet["fields"]["scheduleUpdate[updateAt]"] = PAST
        with self.assertRaisesRegex(films.Problem, "new day"):
            peertube_page.upload(self.tube, self.sheet, self.kept, 80)
        self.assertEqual(self.tube.got, b"")

    def test_a_title_that_exists_is_not_uploaded_again(self):
        self.tube.videos = [{"name": "T"}]
        with self.assertRaises(films.Problem):
            peertube_page.upload(self.tube, self.sheet, self.kept, 80)


if __name__ == "__main__":
    unittest.main()
