import re
import unicodedata

from failure import Failure
from phone import has_phone
from run_folder import read_file

MAIL = re.compile(r"[^\s@]+@[^\s@]+\.\w+")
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
        The text in lower case, without accents and other marks on a letter,
        visible or not, with the same line breaks.
    """
    parts = unicodedata.normalize(
        "NFKD", unicodedata.normalize("NFKD", text).casefold()
    )
    plain = "".join(sign for sign in parts if unicodedata.category(sign)[0] != "M")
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
    joined = r"[\W\d_]{0,9}".join(words)
    return re.compile(f"(?<!{LETTER}){joined}(?!{LETTER})")


def is_name(entry):
    """Args:
        entry: one line of the private list.

    Returns:
        False for an empty line, a mail address and a phone number: the text
        check refuses every address and number, listed or not.
    """
    if not entry.strip() or MAIL.fullmatch(entry.strip()):
        return False
    return bool(re.search(LETTER, entry)) or not has_phone(entry)


def read_names(path):
    """Args:
        path: path of the private list, one name, street, mail address or
            phone number per line.

    Returns:
        One pattern per name and street.

    Raises:
        Failure: the list is missing, holds no name or is not readable.
    """
    lines = enumerate(read_file(path).split("\n"), start=1)
    names = [pattern(entry, line) for line, entry in lines if is_name(entry)]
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
