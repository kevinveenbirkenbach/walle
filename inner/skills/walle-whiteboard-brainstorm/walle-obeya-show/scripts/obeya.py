import wb

COLUMNS_PER_ROW = 3
WIDTH = (COLUMNS_PER_ROW - 1) * wb.COLUMN_STEP + wb.COLUMN_WIDTH
FREE_AREA = "Deine Notizen: hier einfach schreiben oder zeichnen"
STATUS = f"{wb.WALLE_PREFIX}status_t"


def card(name, at, width, item, style):
    drawn, below = wb.box(name, at, width, item["text"], style)
    for element in drawn:
        element["link"] = item["link"]
    return drawn, below


def column(number, area, at):
    x, y = at
    drawn, y = wb.box(f"{number}_head", (x, y), wb.COLUMN_WIDTH, area["name"], "topic")
    if not area["items"]:
        parts, y = wb.box(f"{number}_empty", (x, y), wb.COLUMN_WIDTH, area["empty"], "note")
        drawn += parts
    for place, item in enumerate(area["items"]):
        parts, y = card(f"{number}_{place}", (x, y), wb.COLUMN_WIDTH, item, area["style"])
        drawn += parts
    return drawn, y


def render(state):
    drawn, top = wb.box("title", (wb.LEFT, wb.TOP), WIDTH, state["title"], "title")
    for name, style in (("goal", "walle"), ("status", "note")):
        parts, top = wb.box(name, (wb.LEFT, top), WIDTH, state[name], style)
        drawn += parts
    areas = state["areas"]
    for first in range(0, len(areas), COLUMNS_PER_ROW):
        columns = [
            column(first + place, area, (wb.LEFT + place * wb.COLUMN_STEP, top))
            for place, area in enumerate(areas[first : first + COLUMNS_PER_ROW])
        ]
        drawn += [element for parts, _ in columns for element in parts]
        top = max(below for _, below in columns) + wb.GAP
    free, _ = wb.box("free", (wb.LEFT, top), WIDTH, FREE_AREA, "note")
    return drawn + free


def merge(board, state):
    kept = [element for element in board["elements"] if not wb.drawn_by_walle(element)]
    return {**board, "elements": kept + render(state)}


def cards(elements):
    return {
        element["id"]: (element["originalText"], element["link"])
        for element in elements
        if element["type"] == "text"
        and wb.drawn_by_walle(element)
        and not element["isDeleted"]
        and element["id"] != STATUS
    }


def is_current(board, state):
    return cards(board["elements"]) == cards(render(state))
