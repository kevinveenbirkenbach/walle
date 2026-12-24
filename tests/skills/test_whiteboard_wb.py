import importlib
import json
import shutil
import subprocess
import unittest

wb = importlib.import_module("inner.skills.walle-whiteboard-brainstorm.scripts.wb")

NODE = shutil.which("node")
URL = json.dumps(wb.dav_url("walle", "Ideen/Tafel 1.whiteboard"))
FAKE_PAGE = """
globalThis.document = {head: {dataset: {requesttoken: 't'}}};
globalThis.window = {__wb: BOARD};
globalThis.fetch = async (url, {method = 'GET', headers, body}) => {
  if (method === 'GET') return {ok: STATUS === 200, status: STATUS, text: async () => 'board',
                                headers: new Map([['OC-ETag', '"1"']])};
  console.log(JSON.stringify({headers, body}));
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


def put_request(status):
    board = wb.merge(board_with(note("h", "Idee")), STATE)
    page = FAKE_PAGE.replace("BOARD", json.dumps(board)).replace("STATUS", str(status))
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
        self.assertEqual(put_request(200)["headers"]["If-Match"], '"1"')

    @unittest.skipUnless(NODE, "needs node")
    def test_a_save_after_a_failed_read_only_creates_a_new_board(self):
        headers = put_request(404)["headers"]
        self.assertEqual(headers["If-None-Match"], "*")
        self.assertNotIn("If-Match", headers)

    @unittest.skipUnless(NODE, "needs node")
    def test_put_sends_the_merged_board_as_json_text(self):
        expected = wb.merge(board_with(note("h", "Idee")), STATE)
        self.assertEqual(json.loads(put_request(200)["body"]), expected)

    def test_moving_a_note_is_not_an_edit(self):
        item = note("a", "idea")
        before = wb.snapshot(board_with(item))
        after = wb.snapshot(board_with({**item, "x": 42}))
        self.assertEqual(wb.diff(before, after), wb.UNCHANGED)

    def test_geometry_changes_are_visible(self):
        for kind, field, value in [
            ("rectangle", "width", 5),
            ("rectangle", "height", 7),
            ("line", "points", [[0, 0], [1, 2]]),
        ]:
            item = {**note("a", ""), "type": kind, "width": 1, "height": 2, "points": []}
            before = wb.snapshot(board_with(item))
            after = wb.snapshot(board_with({**item, field: value}))
            self.assertNotEqual(wb.diff(before, after), wb.UNCHANGED)

    def test_incomplete_topic_is_rejected_before_rendering(self):
        with self.assertRaises(ValueError):
            wb.render({**STATE, "topics": [{}]})
