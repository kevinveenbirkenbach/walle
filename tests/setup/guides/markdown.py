import html
import re
import unicodedata
from collections import Counter
from typing import NamedTuple

VALUE = r"(?:\"[^\"]*\"|'[^']*'|<[^<>]*>|[^\s\"'<])*"
PLACEHOLDER = re.compile(r"<[^<>]*>|\.\.\.|…|\$\{\w+\}|\$\w+")
EXTERNAL = re.compile(r"[a-z][a-z0-9+.-]*:|//", re.IGNORECASE)
FOREIGN = re.compile(rf"\[[^\[\]]*\](?=\(\s*<?(?:{EXTERNAL.pattern}))", re.IGNORECASE)
FENCE = re.compile(r"^[\s>]*(?:(?:[-*+]|\d+[.)])\s+)?(`{3,}|~{3,})\s*([^\s`]*)[^`]*$")
FRONT_MATTER = re.compile(r"\A---\n.*?\n---[ \t]*$", re.DOTALL | re.MULTILINE)
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
SPAN = re.compile(r"(?<!`)(`+)(?!`)((?:(?!\n\s*(?:\n|\|)).)+?)(?<!`)\1(?!`)", re.DOTALL)
LINK = re.compile(r"\]\(\s*(<[^<>\n]*>|(?:[^\s()]|\([^\s()]*\))*)")
DEFINITION = re.compile(r"^ {0,3}\[[^\]^][^\]]*\]:\s*(<[^<>\n]*>|\S+)", re.MULTILINE)
ATTRIBUTE = re.compile(r"<\w[^<>]*?\s(?:href|src)\s*=\s*[\"']([^\"']*)[\"']")
HEADING = re.compile(
    r"^[ >]*#{1,6}[ \t]+(?P<atx>.*?)(?:[ \t]+#+)?[ \t]*$"
    r"|^(?P<setext>[^\s|>#-][^\n]*)\n {0,3}(?:=+|-+)[ \t]*$"
    r"|<h[1-6]\b[^>]*>(?P<tag>.*?)</h[1-6]>",
    re.MULTILINE | re.DOTALL,
)
NAMED_ANCHOR = re.compile(r"<\w[^<>]*?\s(?:id|name)\s*=\s*[\"']([^\"']+)[\"']")
SHELL = ("", "bash", "sh", "shell", "console")
JOINERS = "\u200c\u200d"


class Piece(NamedTuple):
    line: int
    text: str


class Guide(NamedTuple):
    path: str
    spans: list
    blocks: list
    commands: list
    links: list
    prose: str
    anchors: set


def blank(match):
    """Args:
        match: the match whose text disappears.

    Returns:
        As many characters, all blank, with the line breaks in place.
    """
    return re.sub(r"[^\n]", " ", match[0])


def join_lines(code):
    """Args:
        code: (True for the shell, piece) for every line of one code block.

    Returns:
        The same with every line that ends in a backslash joined to the next.
    """
    joined = []
    for shell, piece in code:
        if joined and joined[-1][1].text.endswith("\\"):
            first = joined.pop()[1]
            piece = Piece(first.line, first.text[:-1] + piece.text)
        joined.append((shell, piece))
    return joined


def cut_blocks(text):
    """Args:
        text: a whole Markdown file.

    Returns:
        The text with every fenced code block blanked, and (True for the shell,
        piece) for every line of those blocks.
    """
    kept, code, block, fence, language = [], [], [], None, None
    for number, line in enumerate(text.split("\n"), 1):
        match = FENCE.match(line)
        if fence is None and match:
            fence, language = match[1], match[2].lower()
        elif fence is None:
            kept.append(line)
            continue
        elif match and match[1].startswith(fence) and not match[2]:
            code, block, fence = code + join_lines(block), [], None
        else:
            block.append((language in SHELL, Piece(number, line.strip())))
        kept.append("")
    return "\n".join(kept), code + join_lines(block)


def slug(heading):
    """Args:
        heading: the text of a heading as written in Markdown or HTML.

    Returns:
        The anchor GitHub gives it: tags and formatting gone, in lower case,
        only letters, marks, digits, joiners, hyphens and underscores left,
        and a hyphen for every space.
    """
    parts = re.split(r"(`+)(.+?)\1", heading)
    for index in range(0, len(parts), 3):
        plain = re.sub(r"!\[[^\]]*\]\([^)]*\)|<[^>]*>", "", parts[index])
        plain = re.sub(r"\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])", r"\1", plain)
        plain = re.sub(r"(?<!\w)(_+)(\S|\S.*?\S)\1(?!\w)", r"\2", plain)
        parts[index] = html.unescape(plain)
    del parts[1::3]
    return "".join(
        "-" if letter == " " else letter
        for letter in "".join(parts).strip().lower()
        if letter in " -" + JOINERS
        or unicodedata.category(letter)[0] in "LM"
        or unicodedata.category(letter) in ("Nd", "Nl", "Pc")
    )


def find_anchors(text):
    """Args:
        text: a Markdown file without front matter and code blocks.

    Returns:
        Every anchor a link can lead to; a repeated heading gets -1, -2, ...
    """
    anchors, seen = set(NAMED_ANCHOR.findall(text)), Counter()
    for match in HEADING.finditer(text):
        name = slug(match[match.lastgroup])
        anchors.add(f"{name}-{seen[name]}" if seen[name] else name)
        seen[name] += 1
    return anchors


def read_guide(path, text):
    """Args:
        path: path of the Markdown file from the root of the repository.
        text: its content.

    Returns:
        The Guide with everything the checks look at.
    """
    body, code = cut_blocks(FRONT_MATTER.sub(blank, text))
    body = COMMENT.sub(blank, body)

    def pieces(pattern, group, source):
        return [
            Piece(
                source.count("\n", 0, match.start(group)) + 1,
                " ".join(match[group].split()),
            )
            for match in pattern.finditer(source)
        ]

    prose = SPAN.sub(blank, body)
    links = [
        Piece(line, target.strip("<>"))
        for pattern in (LINK, DEFINITION, ATTRIBUTE)
        for line, target in pieces(pattern, 1, prose)
    ]
    return Guide(
        path=path,
        spans=pieces(SPAN, 2, FOREIGN.sub(blank, body)),
        blocks=[piece for _, piece in code],
        commands=[piece for shell, piece in code if shell],
        links=links,
        prose=body,
        anchors=find_anchors(body),
    )
