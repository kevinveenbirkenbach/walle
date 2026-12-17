"""Deterministic helpers for a Nextcloud whiteboard brainstorm.

Goal: save tokens. The agent never reads the raw board JSON (can be MBs).
It reads only the compact diff printed by `diff_summary`, and it never
hand-writes Excalidraw JSON: `render` builds Walle's elements from a small
state dict.

Ownership: elements whose id starts with WALLE_PREFIX belong to Walle and are
rebuilt on every render. Every other element belongs to the human and is
never modified or deleted.
"""
import hashlib
import json
import textwrap
from urllib.parse import quote

WALLE_PREFIX = "w_"
COLORS = {  # stroke, background
    "title": ("#1971c2", "#a5d8ff"),
    "mohamed": ("#1971c2", "#d0ebff"),
    "walle": ("#2f9e44", "#d3f9d8"),
    "question": ("#f08c00", "#fff3bf"),
    "topic": ("#868e96", "#f1f3f5"),
    "status": ("#868e96", "#ffffff"),
}
COL_W, GAP, LEFT = 340, 30, 40

JS_GET = """(async()=>{const t=(window.OC&&OC.requestToken)||document.head.dataset.requesttoken;
const r=await fetch(%s,{headers:{requesttoken:t}});return r.status==200?await r.text():'ERR'+r.status})()"""
JS_PUT = """(async()=>{const t=(window.OC&&OC.requestToken)||document.head.dataset.requesttoken;
const r=await fetch(%s,{method:'PUT',headers:{requesttoken:t,'Content-Type':'application/json'},body:window.__wb});return r.status})()"""


def dav_url(folder, name, user="walle"):
    return "/remote.php/dav/files/%s/%s/%s" % (user, quote(folder), quote(name))


def human_items(board):
    out = []
    for e in board.get("elements", []):
        if e.get("isDeleted") or str(e.get("id", "")).startswith(WALLE_PREFIX):
            continue
        text = (e.get("text") or "").strip()
        out.append({"id": e["id"], "kind": e["type"], "text": text,
                    "pos": (round(e.get("x", 0)), round(e.get("y", 0)))})
    return out


def _fp(item):
    return hashlib.sha1(json.dumps(item, sort_keys=True).encode()).hexdigest()[:12]


def snapshot(board):
    return {i["id"]: {"fp": _fp(i), "text": i["text"], "kind": i["kind"]}
            for i in human_items(board)}


def diff(old, new):
    added = [k for k in new if k not in old]
    changed = [k for k in new if k in old and new[k]["fp"] != old[k]["fp"]]
    removed = [k for k in old if k not in new]
    return added, changed, removed


def diff_summary(old, new):
    a, c, r = diff(old, new)
    lines = []
    for k in a:
        t = new[k]["text"].replace("\n", " / ")
        lines.append("NEU: " + t if t else "NEU (%s ohne Text)" % new[k]["kind"])
    for k in c:
        lines.append("GEAENDERT: " + new[k]["text"].replace("\n", " / "))
    for k in r:
        lines.append("GELOESCHT: " + old[k]["text"].replace("\n", " / "))
    return "\n".join(lines) if lines else "keine Aenderungen"


def _wrap(text, width_px, fs):
    chars = max(8, int(width_px / (fs * 0.6)))
    out = []
    for para in str(text).split("\n"):
        out.extend(textwrap.wrap(para, chars) or [""])
    return "\n".join(out)


def _box(eid, x, y, w, text, kind, fs=16, min_h=60):
    text = _wrap(text, w - 24, fs)
    h = max(min_h, int(len(text.split("\n")) * fs * 1.25) + 28)
    stroke, bg = COLORS[kind]
    rid, tid = WALLE_PREFIX + eid, WALLE_PREFIX + eid + "_t"
    base = {"angle": 0, "opacity": 100, "isDeleted": False, "groupIds": [], "frameId": None,
            "version": 1, "versionNonce": 1, "updated": 1, "link": None, "locked": False,
            "index": None, "roughness": 1, "strokeWidth": 2, "fillStyle": "solid"}
    rect = dict(base, id=rid, type="rectangle", x=x, y=y, width=w, height=h, strokeColor=stroke,
                backgroundColor=bg, roundness={"type": 3}, seed=1,
                boundElements=[{"type": "text", "id": tid}])
    txt = dict(base, id=tid, type="text", x=x + 12, y=y + 14, width=w - 24, height=h - 28,
               text=text, originalText=text, fontSize=fs, fontFamily=5, textAlign="left",
               verticalAlign="top", strokeColor="#1e1e1e", backgroundColor="transparent",
               containerId=rid, autoResize=True, lineHeight=1.25, strokeWidth=1, seed=2,
               boundElements=[])
    return [rect, txt], h


def render(state):
    """state = {title, stand, phase, topics:[{name, mohamed:[..], walle:str, questions:[..]}]}"""
    els = []
    legend = ("BLAU = Mohamed (deine Ideen)  |  GRUEN = Walle (Ordnung)  |  "
              "GELB = offene Frage  |  Frei schreiben: unterhalb der Linie")
    e, _ = _box("title", LEFT, 30, 700, state.get("title", "Ideen-Tafel"), "title", 24, 70)
    els += e
    e, _ = _box("status", LEFT + 740, 30, 320, "Stand: %s\nPhase: %s" % (
        state.get("stand", "-"), state.get("phase", "-")), "status", 16, 70)
    els += e
    e, _ = _box("legend", LEFT, 125, 1060, legend, "status", 14, 40)
    els += e
    bottom = 190
    for n, t in enumerate(state.get("topics", [])):
        x = LEFT + n * (COL_W + GAP)
        y = 190
        e, h = _box("t%d_h" % n, x, y, COL_W, "%d. %s" % (n + 1, t["name"]), "topic", 18, 50)
        els += e
        y += h + 14
        notes = "\n".join("- " + s for s in t.get("mohamed", [])) or "(noch nichts von Mohamed)"
        e, h = _box("t%d_m" % n, x, y, COL_W, notes, "mohamed")
        els += e
        y += h + 14
        e, h = _box("t%d_w" % n, x, y, COL_W, t.get("walle") or "(noch keine Zusammenfassung)", "walle")
        els += e
        y += h + 14
        qs = t.get("questions", [])
        if qs:
            e, h = _box("t%d_q" % n, x, y, COL_W, "\n".join("? " + q for q in qs), "question")
            els += e
            y += h + 14
        bottom = max(bottom, y)
    free_y = bottom + 30  # dashed line sits below the longest column
    els.append({"id": WALLE_PREFIX + "line", "type": "line", "x": LEFT, "y": free_y,
                "width": 1060, "height": 0, "points": [[0, 0], [1060, 0]], "angle": 0,
                "strokeColor": "#868e96", "backgroundColor": "transparent", "fillStyle": "solid",
                "strokeWidth": 2, "strokeStyle": "dashed", "roughness": 1, "opacity": 100,
                "isDeleted": False, "groupIds": [], "frameId": None, "version": 1,
                "versionNonce": 1, "updated": 1, "link": None, "locked": False, "index": None,
                "seed": 3, "boundElements": [], "roundness": None})
    e, _ = _box("free", LEFT, free_y + 10, 520,
                "Mohameds freie Ablage: hier einfach schreiben oder zeichnen", "mohamed", 14, 44)
    els += e
    return els


def merge(board, state):
    """Keep every human element untouched, replace all Walle elements."""
    board = dict(board) if board else {
        "type": "excalidraw", "version": 2, "source": "https://github.com/nextcloud/whiteboard",
        "appState": {"viewBackgroundColor": "#ffffff"}, "files": {}}
    keep = [e for e in board.get("elements", []) if not str(e.get("id", "")).startswith(WALLE_PREFIX)]
    board["elements"] = keep + render(state)
    return board
