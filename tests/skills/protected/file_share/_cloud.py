import contextlib
import io
import json
import os
import secrets
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, quote, unquote, urlsplit

import file_share as module

ADDRESS = "https://cloud.example.org"
KEY = {"user": "robot", "password": secrets.token_urlsafe()}
HOME = module.FILES + "robot"
FOLDERS = ("/", "/Work", "/Work/Plans", "/Safe", "/Safe/deep")
TREE = (*FOLDERS, "/Work/Plans/a ü.pdf", "/Safe/deep/Store.KDBX")


class Answer(io.BytesIO):
    def __init__(self, status, body):
        super().__init__(body.encode())
        self.status, self.headers = status, {}


class FakeCloud:
    def __init__(self):
        self.shares, self.calls = [], []
        self.stores = {}
        self.refuses = None

    def add(self, path, kind, name, rights):
        share = {
            "id": str(len(self.shares) + 1),
            "path": path,
            "share_type": kind,
            "share_with": name,
            "permissions": rights,
            "file_source": TREE.index(path),
            "password": None,
            "expiration": None,
            "url": f"{ADDRESS}/s/token{len(self.shares) + 1}",
        }
        self.shares.append(share)
        return share

    def created(self):
        return [form for method, _, form in self.calls if method == "POST"]

    def open(self, request, timeout):
        parts = urlsplit(request.full_url)
        method = request.get_method()
        form = {name: found[0] for name, found in parse_qs((request.data or b"").decode()).items()} if method == "POST" else {}
        self.calls.append((method, f"{parts.scheme}://{parts.netloc}", form))
        if method == "PROPFIND":
            return self.listing(unquote(parts.path).removeprefix(HOME))
        if parts.path == module.ACCOUNT:
            return self.say(200, {"id": "robot"})
        if method == "POST":
            return self.take(form)
        path = parse_qs(parts.query)["path"][0]
        return self.say(200, [share for share in self.shares if share["path"] == path])

    @staticmethod
    def say(status, data):
        return Answer(status, json.dumps({"ocs": {"meta": {"message": "a reason"}, "data": data}}))

    def take(self, form):
        if self.refuses:
            return self.say(self.refuses, [])
        name = form["shareWith"] if "shareWith" in form else None
        share = self.add(form["path"], int(form["shareType"]), name, int(form["permissions"]))
        share.update(self.stores)
        return self.say(200, share)

    @staticmethod
    def listing(path):
        if path not in TREE:
            return Answer(404, "")
        rows = "".join(
            f"<d:response><d:href>{quote(HOME + each)}{'/' if each in FOLDERS else ''}</d:href><d:propstat><d:prop><oc:fileid>{number}</oc:fileid>"
            f"<d:resourcetype>{'<d:collection/>' if each in FOLDERS else ''}</d:resourcetype></d:prop></d:propstat></d:response>"
            for number, each in enumerate(TREE)
            if each == path or each.rpartition("/")[0] == path
        )
        return Answer(207, f'<d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">{rows}</d:multistatus>')


class CloudCase(unittest.TestCase):
    def setUp(self):
        self.cloud = FakeCloud()
        self.enterContext(patch.object(module.core, "make_opener", return_value=self.cloud))
        self.key = self.enterContext(patch.object(module, "stored_key", return_value=KEY))
        self.enterContext(patch.dict(os.environ, {module.ADDRESS: ADDRESS}))

    def run_it(self, *words):
        """Returns:
            Exit code and everything that was printed.
        """
        with contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(said):
            code = module.main([*words, "--entry", "Some/entry"])
        self.assertNotIn(KEY["password"], said.getvalue())
        return code, said.getvalue()

    def works(self, *words):
        code, said = self.run_it(*words)
        self.assertEqual(0, code, said)
        return said

    def fails(self, *words):
        code, said = self.run_it(*words)
        self.assertEqual(1, code, said)
        self.assertNotIn("unexpected", said)
        return said
