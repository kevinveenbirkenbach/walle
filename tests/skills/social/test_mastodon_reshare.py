import importlib.util
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

PATH = Path(__file__).resolve().parents[3] / "inner/skills/care/walle-mastodon-reshare/scripts/mastodon_reshare.py"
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
        with patch.object(MODULE, "boosted", return_value=confirmed), patch.object(MODULE, "boost_all", return_value=0) as boost:
            MODULE.main()
        return boost.call_args.args[0] if boost.called else []

    def test_only_our_own_public_post_is_boosted(self):
        client = Mock()
        client.get.return_value = {"statuses": [status(VIDEO, "other@video.veen.world", "public") | {"id": "1"}]}
        with self.assertRaises(MODULE.ApiError):
            MODULE.boost(client, VIDEO)
        client.post.assert_not_called()
        client.get.return_value["statuses"].append(status(VIDEO, OWN, "public") | {"id": "2"})
        MODULE.boost(client, VIDEO)
        self.assertEqual(client.post.call_args.args[0], "v1/statuses/2/reblog")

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
