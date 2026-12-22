from __future__ import annotations

import re
import unicodedata

WORD = re.compile(r"[^\W\d_]+")
GREETING = r"(?:h?e[ijy]|[hpt]?ai|[hp]?ay|hi|high|he|eh|k)"
NAME = r"[wv](?:a{1,2}r?l{1,2}(?:e|a|i|y|u|ey|ie|ee|er|et)?|ol{1,2}(?:e|i|y))"
PHRASE = re.compile(f"{GREETING}{NAME}|awally|awalle")
ENDINGS = ("li", "le", "lee")
LETTERS = ("-e", "-i", "-y", " e", " y")
SENTENCE = re.compile(r"[.!?]")
LEAD = 4
SPAN = 3
MUTE = {"mute", "stumm", "mjut", "mut", "mikro aus", "mikrofon aus", "sei taub", "hor weg", "mute yourself", "microphone off", "stop listening"}
STOP = {"stop", "stopp", "halt", "ruhe", "still", "sei still", "abbrechen", "vergiss es", "cancel", "be quiet", "never mind", "nevermind"}


def fold(text: str) -> str:
    """Args:
        text: any words.

    Returns:
        The same words in lower case, without accents.
    """
    split = unicodedata.normalize("NFD", text.casefold())
    return "".join(letter for letter in split if not unicodedata.combining(letter))


def _belongs(name: tuple[str, int], ending: tuple[str, int], transcript: str) -> bool:
    between = transcript[name[1] : ending[1] - len(ending[0])]
    if not name[0].endswith("l"):
        return False
    return ending[0] in ENDINGS or between + ending[0] in LETTERS


def request(transcript: str) -> str | None:
    """Args:
        transcript: what the local recogniser wrote down, the wake phrase included.

    Returns:
        The words after the wake phrase, empty when nothing followed, or None when the wake phrase is not there.
    """
    words = [(fold(found.group()), found.end()) for found in WORD.finditer(transcript)]
    for first in range(min(LEAD, len(words))):
        for count in range(1, SPAN + 1):
            last = first + count
            if last > len(words) or not PHRASE.fullmatch("".join(word for word, _ in words[first:last])):
                continue
            if last < len(words) and _belongs(words[last - 1], words[last], transcript):
                last += 1
            return transcript[words[last - 1][1] :].lstrip(" \t\r\n,.;:!?-…\"'“”„«»")
    return None


def _plain(text: str) -> str:
    return " ".join(fold(found.group()) for found in WORD.finditer(text))


def is_mute(text: str) -> bool:
    """Args:
        text: the words after the wake phrase.

    Returns:
        True when they, or their first sentence, only ask him to stop listening.
    """
    return _plain(text) in MUTE or _plain(SENTENCE.split(text.strip())[0]) in MUTE


def is_stop(text: str) -> bool:
    """Args:
        text: the words after the wake phrase.

    Returns:
        True when they only ask him to end what he is saying.
    """
    return _plain(text) in STOP
