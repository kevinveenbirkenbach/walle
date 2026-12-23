import re
import unicodedata

from failure import Failure
from run_folder import read_file

LETTER = r"[^\W\d_]"
WORD = r"[^\W_]+"
SIGN = r"(?:\. ?|[ '’-])_*"
EDGE = r"_*(?:\._*)?"
ONE_NAME = re.compile(rf"{EDGE}{WORD}(?:(?:_+(?:{SIGN})?|{SIGN}){WORD})*{EDGE}")
JOINING = {"and", "or", "und", "oder"}
SPECIAL = str.maketrans(
    {"ł": "l", "ø": "o", "đ": "d", "ð": "d", "ı": "i", "æ": "ae", "œ": "oe", "þ": "th"}
)


def fold(text):
    """Args:
        text: any text.

    Returns:
        The text in lower case and without accents, with the same line breaks.
    """
    parts = unicodedata.normalize(
        "NFKD", unicodedata.normalize("NFKD", text).casefold()
    )
    plain = "".join(sign for sign in parts if not unicodedata.combining(sign))
    return plain.translate(SPECIAL)


def pattern(name, line):
    """Args:
        name: one name of the list.
        line: number of its line in the list.

    Returns:
        Pattern that finds the name as a whole word in folded text.

    Raises:
        Failure: the line holds no name or more than one.
    """
    words = re.findall(f"{LETTER}+", fold(name))
    whole = unicodedata.normalize("NFC", name.strip())
    if not words or JOINING & set(words) or not ONE_NAME.fullmatch(whole):
        raise Failure(f"Line {line} of the name list is not just one name.")
    joined = r"[\W\d_]{0,3}".join(words)
    return re.compile(f"(?<!{LETTER}){joined}(?!{LETTER})")


def read_names(path):
    """Args:
        path: path of the private name list, one name per line.

    Returns:
        One pattern per name.

    Raises:
        Failure: the list is missing, empty or not readable.
    """
    lines = enumerate(read_file(path).split("\n"), start=1)
    names = [pattern(name, line) for line, name in lines if name.strip()]
    if not names:
        raise Failure(f"The name list {path} has no name in it.")
    return names


def find_names(text, names):
    """Args:
        text: the text to check.
        names: patterns from read_names.

    Returns:
        Numbers of the lines that hold a listed name.
    """
    folded = fold(text)
    starts = [hit.start() for name in names for hit in name.finditer(folded)]
    return sorted({folded.count("\n", 0, start) + 1 for start in starts})
