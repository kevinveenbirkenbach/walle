import importlib
import sys
import unittest
import unittest.mock

BOARD_SKILL = "inner.skills.walle-whiteboard-brainstorm"
wb = importlib.import_module(f"{BOARD_SKILL}.scripts.wb")
with unittest.mock.patch.dict(sys.modules, {"wb": wb}):
    obeya = importlib.import_module(f"{BOARD_SKILL}.walle-obeya-show.scripts.obeya")

NOTE = {"id": "n", "type": "text", "text": "slower", "originalText": "slower", "isDeleted": False}


def area(number, texts):
    items = [{"text": text, "link": f"https://example.org/{text[:3]}"} for text in texts]
    return {"name": f"Area {number}", "style": "question", "empty": "nothing", "items": items}


def state(status):
    areas = [area(0, ["one", "two " * 40]), area(1, []), area(2, ["six"]), area(3, ["ten"])]
    return {"title": "Obeya", "goal": "One goal", "status": status, "areas": areas}


class ObeyaTest(unittest.TestCase):
    def test_boxes_do_not_overlap(self):
        boxes = [item for item in obeya.render(state("now")) if item["type"] == "rectangle"]
        for number, one in enumerate(boxes):
            for other in boxes[number + 1 :]:
                apart = (
                    one["x"] + one["width"] <= other["x"]
                    or other["x"] + other["width"] <= one["x"]
                    or one["y"] + one["height"] <= other["y"]
                    or other["y"] + other["height"] <= one["y"]
                )
                self.assertTrue(apart, (one["id"], other["id"]))

    def test_note_of_the_person_stays(self):
        board = obeya.merge({**wb.new_board(), "elements": [NOTE]}, state("now"))
        again = obeya.merge(board, state("now"))
        self.assertIn(NOTE, again["elements"])
        self.assertEqual(len(board["elements"]), len(again["elements"]))

    def test_new_time_alone_is_no_change(self):
        board = obeya.merge(wb.new_board(), state("morning"))
        self.assertTrue(obeya.is_current(board, state("evening")))

    def test_changed_link_is_a_change(self):
        board = obeya.merge(wb.new_board(), state("now"))
        changed = state("now")
        changed["areas"][0]["items"][0]["link"] = "https://example.org/new"
        self.assertFalse(obeya.is_current(board, changed))

    def test_empty_area_says_so(self):
        texts = [text for text, _ in obeya.cards(obeya.render(state("now"))).values()]
        self.assertIn("nothing", texts)
