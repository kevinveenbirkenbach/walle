import html
import re
import sys
import unicodedata
from functools import lru_cache
from urllib.parse import unquote

HEX = "[0-9a-fA-F]"
ESCAPE = re.compile(rf"\\(?:x({HEX}{{2}})|u({HEX}{{4}})|u\{{({HEX}{{1,6}})\}}|U({HEX}{{8}})|[bfnrtv])")
ESCAPED_MARK = re.compile(r'\\(["/])')
BYTES = re.compile(rf"(?:\\x{HEX}{{2}}|\\[0-3][0-7]{{2}})+")
ZEROS, NO_LETTER = re.compile(rf"(&#[xX]?)0+(?={HEX})"), re.compile(r"&#[0-9]{8,}")
BLANK = " "
ROUNDS = 2
NOT_ASCII = re.compile(r"[^\x00-\x7f]")
UNSEEN = re.compile(
    r"[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0"
    r"\U0001d173-\U0001d17a\U000e0000-\U000e0fff]"
)
WITH_E = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ø": "oe", "å": "aa", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "Ø": "Oe", "Å": "Aa"})
WHOLE_LETTERS = str.maketrans({"æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "ħ": "h", "ı": "i"})


@lru_cache(maxsize=None)
def base(letter):
    parts = unicodedata.normalize("NFKD", letter)
    kept = "".join(part for part in parts if not unicodedata.combining(part))
    return kept.casefold().translate(WHOLE_LETTERS)


def plain(text):
    return NOT_ASCII.sub(lambda letter: base(letter[0]), text.casefold())


def spelled(text):
    """
    Args:
        text: A text or a line of the list.

    Returns:
        It in small letters without accents, once with ae for ä and once with a.
    """
    composed = unicodedata.normalize("NFC", text)
    return {plain(composed), plain(composed.translate(WITH_E))}


def meant(code):
    """
    Args:
        code: A letter as a program or a data file writes it, such as \\xf6.

    Returns:
        That letter, a blank for one that only moves the cursor.
    """
    number = int(next(filter(None, code.groups()), "20"), 16)
    return chr(number) if ord(BLANK) < number <= sys.maxunicode else BLANK


def from_bytes(run):
    codes = (int(code[1:], 16) if code[0] == "x" else int(code, 8) for code in run[0].split("\\")[1:])
    return bytes(codes).decode("utf-8", "replace")


def from_page(text):
    return html.unescape(NO_LETTER.sub(BLANK, ZEROS.sub(r"\1", text)))


def from_program(text):
    """
    Args:
        text: A text as a program or a data file holds it.

    Returns:
        The text it means; two escapes that are one letter become this letter.
    """
    letters = ESCAPE.sub(meant, ESCAPED_MARK.sub(r"\1", text))
    return letters.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def from_git(text):
    return BYTES.sub(from_bytes, text)


DECODERS = (("%", unquote), ("&", from_page), ("\\", from_program), ("\\", from_git))


def forms(text):
    """
    Args:
        text: What would become public.

    Returns:
        What a reader, a browser or a program makes of it, also when one wrote it for the other.
    """
    found = {text}
    for _ in range(ROUNDS):
        found |= {decode(form) for form in found for sign, decode in DECODERS if sign in form}
    return found | {UNSEEN.sub("", form) for form in found}


def readings(text):
    return {reading for form in forms(text) for reading in spelled(form)}
