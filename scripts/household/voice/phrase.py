from __future__ import annotations

import re
import unicodedata

from scripts.household.voice.config import THING, Orders

WORD = re.compile(r"[^\W\d_]+")
BEFORE = r"\W*(?:(?:[^\W\d_]+[^\w.!?]+)?[^\W\d_]+[.!?…]+\W+)?"
GREETING = r"(?:hey|hei|hej|ej|hay|hai|hi|he|ei|ai|ay|ey|eh)[ ,-]+|k[., ]+"
NAME = r"walle|wall?y|walli|walley|wallie|wallee|warle?y|valle|wall[ -]e|wall?[ ,-]+(?:lee|le|li)"
JOINED = r"(?:hey|hei|hai|hi|ei|ai|kai|pai)(?:[wv]all?e|wally|walli)"
WHOLE = r"(?![\w'’]|-\w)"
CALLED = r"(?:wall|wale|wal)(?= *(?:[,.]|$))"
PHRASE = re.compile(f"{BEFORE}(?:(?:{GREETING})(?:(?:{NAME}){WHOLE}|{CALLED})|(?:{JOINED}){WHOLE})")
SENTENCE = re.compile(r"[.!?]")
NEXT_SENTENCE = re.compile(r"[.!?]\s")
EDGE = " \t\r\n,.;:!?-–…\"'“”„«»()"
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
    return transcript[found.end() :].lstrip(EDGE) if found else None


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


def _bare(word: str) -> str:
    return _plain(word).replace(" ", "")


def _joined(words: list[str], around: set[str]) -> str:
    return "".join(bare for bare in map(_bare, words) if bare not in around)


def asks_for(text: str, sentences: tuple[str, ...], around: tuple[str, ...]) -> bool:
    """Args:
        text: the words after the wake phrase.
        sentences: what somebody says to ask for it.
        around: words that may stand anywhere in it and change nothing.

    Returns:
        True when they, or their first sentence, are one of the sentences; case, punctuation and gaps inside a word do not count.
    """
    small = set(map(_bare, around))
    wanted = {_joined(sentence.split(), small) for sentence in sentences} - {""}
    return any(_joined(part.split(), small) in wanted for part in (text, SENTENCE.split(text.strip())[0]))


def _core(words: list[str], around: set[str]) -> list[str]:
    used = [at for at, word in enumerate(words) if _bare(word) not in around and any(map(str.isalnum, word))]
    return words[used[0] : used[-1] + 1] if used else []


def _between(words: list[str], fixed: str, around: set[str]) -> list[str]:
    head, tail = (_joined(part.split(), around) for part in fixed.split(THING))
    starts = [at for at in range(len(words) + 1) if _joined(words[:at], around) == head]
    ends = [at for at in range(len(words) + 1) if _joined(words[at:], around) == tail]
    if not (head or tail) or not starts or not ends:
        return []
    return _core(words[starts[0] : ends[-1]], around)


def thing(text: str, orders: Orders) -> str:
    """Args:
        text: the words after the wake phrase.
        orders: the table [orders] of the config.

    Returns:
        What shall go on the shopping list, in the words of the recogniser; empty when they are a question, more than one sentence or anything else.
    """
    around, never = set(map(_bare, orders.around)), set(map(_bare, orders.never))
    words = text.split()
    found = [rest for fixed in orders.shopping if (rest := _between(words, fixed, around))]
    rest = min(found, key=len, default=[])
    named = "".join(filter(str.isprintable, " ".join(rest))).strip(EDGE)
    refused = "?" in text or NEXT_SENTENCE.search(named) or never & set(map(_bare, rest))
    return "" if refused else named
