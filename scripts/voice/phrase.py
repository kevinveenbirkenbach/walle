from __future__ import annotations

import re
import unicodedata

WORD = re.compile(r"[^\W\d_]+")
BEFORE = r"\W*(?:(?:[^\W\d_]+[^\w.!?]+)?[^\W\d_]+[.!?…]+\W+)?"
GREETING = r"(?:hey|hei|hej|ej|hay|hai|hi|he|ei|ai|ay|ey|eh)[ ,-]+|k[., ]+"
NAME = r"walle|wall?y|walli|walley|wallie|wallee|warle?y|valle|wall[ -]e|wall?[ ,-]+(?:lee|le|li)"
JOINED = r"(?:hey|hei|hai|hi|ei|ai|kai|pai)(?:[wv]all?e|wally|walli)"
WHOLE = r"(?![\w'’]|-\w)"
# Exception: these are also plain words, such as in "Hi, Wale sind groß", so they count only as a name that is called.
CALLED = r"(?:wall|wale|wal)(?= *(?:[,.!?;:…]|$))"
PHRASE = re.compile(f"{BEFORE}(?:(?:{GREETING})(?:(?:{NAME}){WHOLE}|{CALLED})|(?:{JOINED}){WHOLE})")
SENTENCE = re.compile(r"[.!?]")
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


def request(transcript: str) -> str | None:
    """Args:
        transcript: what the local recogniser wrote down, the wake phrase included.

    Returns:
        The words after the wake phrase, empty when nothing followed, or None when the sentence does not begin with it.
    """
    found = PHRASE.match("".join(fold(letter)[:1] or letter for letter in transcript))
    return transcript[found.end() :].lstrip(" \t\r\n,.;:!?-…\"'“”„«»") if found else None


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
