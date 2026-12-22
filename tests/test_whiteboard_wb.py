import importlib
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "inner" / "skills" / "whiteboard-brainstorm" / "scripts"
sys.path.insert(0, str(SCRIPTS))

wb = importlib.import_module("wb")

NODE = shutil.which("node")
URL = json.dumps(wb.dav_url("walle", "Ideen/Tafel 1.whiteboard"))
FAKE_PAGE = """
globalThis.document = {head: {dataset: {requesttoken: 't'}}};
globalThis.window = {__wb: '{}'};
globalThis.fetch = async (url, {method = 'GET', headers}) => {
  if (method === 'GET') return {ok: STATUS === 200, status: STATUS, text: async () => 'board',
                                headers: new Map([['OC-ETag', '"1"']])};
  console.log(JSON.stringify(headers));
  return {status: 204};
};
"""
STATE = {
    "title": "Ideen",
    "stand": "heute",
    "phase": "sammeln",
    "topics": [
        {"name": "Garten", "person": ["Tomaten", "Kräuter " * 30], "walle": "Beet", "questions": ["Wo?"]},
        {"name": "Küche", "person": [], "walle": "", "questions": []},
    ],
}


def note(name, text):
    return {"id": name, "type": "text", "text": text, "x": 1, "y": 1100, "isDeleted": False}


def board_with(*elements):
    return {**wb.new_board(), "elements": list(elements)}


def put_headers(status):
    page = FAKE_PAGE.replace("STATUS", str(status))
    script = f"{page}\nawait {wb.JS_GET % URL};\nawait {wb.JS_PUT % URL};"
    done = subprocess.run(
        [NODE, "--input-type=module", "--eval", script], capture_output=True, text=True, check=True
    )
    return json.loads(done.stdout)


class WhiteboardTest(unittest.TestCase):
    def test_a_merge_keeps_the_persons_elements_and_redraws_only_walles(self):
        once = wb.merge(board_with(note("h1", "Idee")), STATE)
        self.assertIn(note("h1", "Idee"), once["elements"])
        self.assertEqual(wb.merge(once, STATE), once)

    def test_only_the_persons_elements_reach_the_snapshot(self):
        board = wb.merge(board_with(note("h1", "Idee"), {**note("h2", "weg"), "isDeleted": True}), STATE)
        self.assertEqual(list(wb.snapshot(board)), ["h1"])

    def test_a_stored_snapshot_of_the_same_board_shows_no_change(self):
        board = board_with(note("a", "1"))
        stored = json.loads(json.dumps(wb.snapshot(board)))
        self.assertEqual(wb.diff(stored, wb.snapshot(board)), wb.UNCHANGED)

    def test_the_diff_has_one_line_per_new_changed_and_deleted_element(self):
        old = wb.snapshot(board_with(note("a", "1"), note("b", "2"), note("same", "gleich")))
        new = wb.snapshot(board_with(note("a", "1\nneu"), note("c", "3"), note("same", "gleich")))
        lines = wb.diff(old, new).splitlines()
        self.assertEqual([line.split(": ", 1)[1] for line in lines], ["3", "1 / neu", "2"])
        self.assertEqual(len({line.split(": ", 1)[0] for line in lines}), 3)

    def test_the_free_area_starts_below_the_longest_column(self):
        drawn = {element["id"]: element for element in wb.render(STATE)}
        free = drawn.pop("w_free")
        line = drawn.pop("w_line")
        drawn.pop("w_free_t")
        self.assertGreater(line["y"], max(element["y"] + element["height"] for element in drawn.values()))
        self.assertGreater(free["y"], line["y"])

    @unittest.skipUnless(NODE, "needs node")
    def test_a_save_only_replaces_the_board_that_was_read(self):
        self.assertEqual(put_headers(200)["If-Match"], '"1"')

    @unittest.skipUnless(NODE, "needs node")
    def test_a_save_after_a_failed_read_only_creates_a_new_board(self):
        headers = put_headers(404)
        self.assertEqual(headers["If-None-Match"], "*")
        self.assertNotIn("If-Match", headers)
