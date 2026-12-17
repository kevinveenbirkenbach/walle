"""Run: python3 test_wb.py"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "inner/skills/whiteboard-brainstorm/scripts"))
import wb  # noqa: E402

STATE = {"title": "T", "stand": "s", "phase": "p", "topics": [
    {"name": "A", "mohamed": ["x"], "walle": "sum", "questions": ["why?"]}]}


def human(i, text):
    return {"id": i, "type": "text", "text": text, "x": 1, "y": 1100, "isDeleted": False}


def test_merge_keeps_human_and_is_idempotent():
    b = wb.merge({"elements": [human("h1", "Idee")]}, STATE)
    again = wb.merge(copy.deepcopy(b), STATE)
    assert len(b["elements"]) == len(again["elements"])
    assert [e for e in again["elements"] if e["id"] == "h1"][0]["text"] == "Idee"


def test_walle_elements_do_not_show_in_human_items():
    b = wb.merge({"elements": [human("h1", "Idee")]}, STATE)
    assert [i["id"] for i in wb.human_items(b)] == ["h1"]


def test_diff_detects_new_changed_removed():
    old = wb.snapshot({"elements": [human("a", "1"), human("b", "2")]})
    new = wb.snapshot({"elements": [human("a", "1 neu"), human("c", "3")]})
    a, c, r = wb.diff(old, new)
    assert (a, c, r) == (["c"], ["a"], ["b"])
    assert "NEU: 3" in wb.diff_summary(old, new)


def test_free_line_below_longest_column():
    b = wb.merge({"elements": []}, STATE)
    line = [e for e in b["elements"] if e["id"] == "w_line"][0]
    col_bottoms = [e["y"] + e["height"] for e in b["elements"]
                   if e["type"] == "rectangle" and e["id"].startswith("w_t")]
    assert line["y"] > max(col_bottoms)


def test_no_change_message():
    s = wb.snapshot({"elements": [human("a", "1")]})
    assert wb.diff_summary(s, s) == "keine Aenderungen"


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
