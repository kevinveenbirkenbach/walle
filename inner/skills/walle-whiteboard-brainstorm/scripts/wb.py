import textwrap
from copy import deepcopy
from urllib.parse import quote

WALLE_PREFIX = "w_"
STYLES = {
    "title": ("#1971c2", "#a5d8ff", 24),
    "topic": ("#868e96", "#f1f3f5", 18),
    "person": ("#1971c2", "#d0ebff", 16),
    "walle": ("#2f9e44", "#d3f9d8", 16),
    "question": ("#f08c00", "#fff3bf", 16),
    "note": ("#868e96", "#ffffff", 14),
}
SHAPE = {
    "angle": 0,
    "opacity": 100,
    "isDeleted": False,
    "groupIds": [],
    "frameId": None,
    "version": 1,
    "versionNonce": 1,
    "updated": 1,
    "link": None,
    "locked": False,
    "index": None,
    "seed": 1,
    "roughness": 1,
    "strokeWidth": 2,
    "fillStyle": "solid",
    "boundElements": [],
    "roundness": None,
}
LEGEND = (
    "BLAU = deine Ideen  |  GRÜN = walles Ordnung  |  "
    "GELB = offene Frage  |  Frei schreiben: unterhalb der Linie"
)
FREE_AREA = "Freie Ablage: hier einfach schreiben oder zeichnen"
NO_IDEAS = "(noch keine Ideen von dir)"
NO_SUMMARY = "(noch keine Zusammenfassung)"
UNCHANGED = "keine Änderungen"

LEFT, TOP, GAP, PADDING = 40, 30, 14, 12
COLUMN_WIDTH, COLUMN_STEP, MIN_COLUMNS = 340, 370, 3
LINE_HEIGHT, CHAR_WIDTH = 1.25, 0.6

JS_GET = """(async()=>{const t=document.head.dataset.requesttoken;
const r=await fetch(%s,{headers:{requesttoken:t}});
window.__wb_etag=r.ok?r.headers.get('OC-ETag'):null;
return r.ok?await r.text():'ERR'+r.status})()"""
JS_PUT = """(async()=>{const t=document.head.dataset.requesttoken,e=window.__wb_etag;
const h={requesttoken:t,'Content-Type':'application/json'};
h[e?'If-Match':'If-None-Match']=e||'*';
const r=await fetch(%s,{method:'PUT',headers:h,body:JSON.stringify(window.__wb)});return r.status})()"""


def dav_url(user, path):
    return f"/remote.php/dav/files/{quote(user)}/{quote(path)}"


def new_board():
    return {
        "type": "excalidraw",
        "version": 2,
        "source": "https://github.com/nextcloud/whiteboard",
        "elements": [],
        "appState": {"viewBackgroundColor": "#ffffff"},
        "files": {},
    }


def drawn_by_walle(element):
    return element["id"].startswith(WALLE_PREFIX)


def geometry(element):
    if element["type"] == "text":
        return None
    fields = ("width", "height", "angle", "points")
    return {field: deepcopy(element[field]) for field in fields if field in element}


def snapshot(board):
    return {
        element["id"]: {
            "kind": element["type"],
            "text": element["text"].strip() if element["type"] == "text" else "",
            "geometry": geometry(element),
        }
        for element in board["elements"]
        if not element["isDeleted"] and not drawn_by_walle(element)
    }


def diff_line(label, item):
    text = item["text"].replace("\n", " / ")
    return f"{label}: {text or '(' + item['kind'] + ')'}"


def content(item):
    return item["kind"], item["text"], item.get("geometry")


def diff(old, new):
    lines = [diff_line("NEU", new[key]) for key in new if key not in old]
    lines += [
        diff_line("GEÄNDERT", new[key])
        for key in new if key in old and content(new[key]) != content(old[key])
    ]
    lines += [diff_line("GELÖSCHT", old[key]) for key in old if key not in new]
    return "\n".join(lines) or UNCHANGED


def wrapped(text, width, size):
    per_line = int(width / (size * CHAR_WIDTH))
    return "\n".join(textwrap.fill(part, per_line) for part in text.split("\n"))


def shape(name, kind, area, look):
    return {"id": WALLE_PREFIX + name, "type": kind, **SHAPE, **area, **look}


def box(name, at, width, text, style):
    x, y = at
    stroke, background, size = STYLES[style]
    text_width = width - 2 * PADDING
    text = wrapped(text, text_width, size)
    text_height = round((text.count("\n") + 1) * size * LINE_HEIGHT)
    height = text_height + 2 * PADDING
    frame = shape(
        name,
        "rectangle",
        {"x": x, "y": y, "width": width, "height": height},
        {
            "strokeColor": stroke,
            "backgroundColor": background,
            "roundness": {"type": 3},
            "boundElements": [{"type": "text", "id": f"{WALLE_PREFIX}{name}_t"}],
        },
    )
    label = shape(
        f"{name}_t",
        "text",
        {"x": x + PADDING, "y": y + PADDING, "width": text_width, "height": text_height},
        {
            "strokeColor": "#1e1e1e",
            "backgroundColor": "transparent",
            "text": text,
            "originalText": text,
            "fontSize": size,
            "fontFamily": 5,
            "textAlign": "left",
            "verticalAlign": "top",
            "containerId": frame["id"],
            "autoResize": True,
            "lineHeight": LINE_HEIGHT,
        },
    )
    return [frame, label], y + height + GAP


def column(number, topic, y):
    x = LEFT + (number - 1) * COLUMN_STEP
    parts = [
        ("topic", f"{number}. {topic['name']}"),
        ("person", "\n".join(f"- {idea}" for idea in topic["person"]) or NO_IDEAS),
        ("walle", topic["walle"] or NO_SUMMARY),
    ]
    if topic["questions"]:
        parts.append(("question", "\n".join(f"? {question}" for question in topic["questions"])))
    drawn = []
    for style, text in parts:
        elements, y = box(f"{number}_{style}", (x, y), COLUMN_WIDTH, text, style)
        drawn += elements
    return drawn, y


def require_keys(data, keys):
    for key in keys:
        if key not in data:
            raise ValueError(f"Missing whiteboard state key: {key}")


def render(state):
    require_keys(state, ("title", "stand", "phase", "topics"))
    for topic in state["topics"]:
        require_keys(topic, ("name", "person", "walle", "questions"))
    width = (max(MIN_COLUMNS, len(state["topics"])) - 1) * COLUMN_STEP + COLUMN_WIDTH
    title, below_title = box("title", (LEFT, TOP), COLUMN_STEP + COLUMN_WIDTH, state["title"], "title")
    status, below_status = box(
        "status",
        (LEFT + 2 * COLUMN_STEP, TOP),
        COLUMN_WIDTH,
        f"Stand: {state['stand']}\nPhase: {state['phase']}",
        "note",
    )
    legend, top = box("legend", (LEFT, max(below_title, below_status)), width, LEGEND, "note")
    columns = [column(number, topic, top) for number, topic in enumerate(state["topics"], start=1)]
    bottom = max([top, *(below for _, below in columns)])
    line = shape(
        "line",
        "line",
        {"x": LEFT, "y": bottom, "width": width, "height": 0},
        {
            "points": [[0, 0], [width, 0]],
            "strokeColor": "#868e96",
            "backgroundColor": "transparent",
            "strokeStyle": "dashed",
        },
    )
    free, _ = box("free", (LEFT, bottom + GAP), width, FREE_AREA, "note")
    topics = [element for drawn, _ in columns for element in drawn]
    return [*title, *status, *legend, *topics, line, *free]


def merge(board, state):
    kept = [element for element in board["elements"] if not drawn_by_walle(element)]
    return {**board, "elements": kept + render(state)}
