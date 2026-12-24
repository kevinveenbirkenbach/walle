import importlib.util
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[2] / "inner/skills/care/walle-mastodon-reshare/scripts/mastodon_reshare.py"
SPEC = importlib.util.spec_from_file_location("mastodon_reshare", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

OWN = "walle@video.veen.world"
VIDEO = "https://video.veen.world/w/abc"
PICTURE = "https://picture.veen.world//p/walle/1"


def status(url, acct, visibility):
    return {"url": url, "account": {"acct": acct}, "visibility": visibility, "reblog": None}


class ReshareTest(unittest.TestCase):
    def test_only_own_public_media_are_picked(self):
        found = MODULE.mirrored([
            status(VIDEO, OWN, "public"), status(PICTURE, "walle@picture.veen.world", "public"),
            status(VIDEO, "other@video.veen.world", "public"), status(VIDEO, OWN, "private"),
            status("https://evil.test/w/abc", OWN, "public"),
        ])
        self.assertEqual(found, [VIDEO, PICTURE])

    def test_boosted_media_are_not_repeated(self):
        done = {"https://picture.veen.world/p/walle/1"}
        self.assertEqual(MODULE.pending([VIDEO, PICTURE, VIDEO], done), [VIDEO])
    def tick(self, confirmed):
        output = StringIO()
        with patch.object(MODULE, "boosted", return_value=confirmed), redirect_stdout(output):
            MODULE.main()
        return json.loads(output.getvalue())["boost"]

    def test_only_confirmed_boosts_are_done(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            path.write_text(json.dumps([VIDEO]))
            posts = [status(url, OWN, "public") for url in (VIDEO, PICTURE)]
            with patch.object(MODULE, "STATE", path), patch.object(MODULE, "public_statuses", return_value=posts):
                self.assertCountEqual(self.tick(set()), [VIDEO, PICTURE])
                self.assertEqual(self.tick({PICTURE}), [VIDEO])
                self.assertEqual(self.tick(set()), [VIDEO])
                self.assertEqual(self.tick(set()), [])
                self.assertEqual(json.loads(path.read_text())["done"], [MODULE.normalise(PICTURE)])
