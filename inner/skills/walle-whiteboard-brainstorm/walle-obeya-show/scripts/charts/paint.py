from html import escape

INK, SOFT, FAINT, PAPER = "#1f2933", "#52606d", "#cbd2d9", "#f7f9fb"
FONT = "Arial, Helvetica, 'DejaVu Sans', sans-serif"
CHAR_WIDTH = 0.6
HATCH = (
    '<defs><pattern id="hatch" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
    '<rect width="10" height="10" fill="#dbeafe"/><rect width="4" height="10" fill="#1d4ed8"/></pattern>'
    '<pattern id="gap" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
    '<rect width="12" height="12" fill="#eef1f4"/><rect width="2" height="12" fill="#9aa5b1"/></pattern></defs>'
)


def number(value):
    return f"{value:.1f}".removesuffix(".0")


def attributes(look):
    values = {key: number(item) if isinstance(item, float) else item for key, item in look.items()}
    return " ".join(f'{key.replace("_", "-")}="{escape(str(item))}"' for key, item in values.items())


def shorten(words, width, size):
    """
    Args:
        words: A line of text.
        width: The room for it.
        size: The font size.

    Returns:
        The line, cut with an ellipsis when it would not fit.
    """
    room = int(width / (size * CHAR_WIDTH))
    return words if len(words) <= room else words[: room - 1].rstrip() + "…"


class Canvas:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self.parts = []

    def add(self, tag, **look):
        self.parts.append(f"<{tag} {attributes(look)}/>")

    def box(self, area, **look):
        x, y, width, height = area
        self.add("rect", x=x, y=y, width=width, height=height, **look)

    def line(self, start, end, **look):
        self.add("line", x1=start[0], y1=start[1], x2=end[0], y2=end[1], **look)

    def text(self, at, words, size, **look):
        style = attributes({"x": float(at[0]), "y": float(at[1]), "font_size": size, "fill": INK, **look})
        self.parts.append(f"<text {style}>{escape(words)}</text>")

    def finish(self):
        """
        Returns:
            The picture as SVG text.
        """
        size = f'width="{self.width}" height="{self.height}" viewBox="0 0 {self.width} {self.height}"'
        head = f'<svg xmlns="http://www.w3.org/2000/svg" {size} font-family="{FONT}">'
        paper = f'<rect width="{self.width}" height="{self.height}" rx="24" fill="{PAPER}"/>'
        return "\n".join([head, HATCH, paper, *self.parts, "</svg>\n"])
