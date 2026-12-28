import json
import re

import remote

LINE = re.compile(r"^\W*(\d+)\W+(\w+)", re.MULTILINE)


def said_by_model(answer, mood):
    """Args:
        answer: the answer of the server.
        mood: the settings of the mood.

    Returns:
        The label for each number.

    Raises:
        Unread: another model answered, or the answer has no text.
    """
    try:
        name, text = answer["model"], answer["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise remote.Unread("the answer has an unknown form") from None
    if mood["answers_as"] not in name:
        raise remote.Unread("another model answered")
    if not text:
        raise remote.Unread("the answer is empty")
    return dict(LINE.findall(text.lower()))


def asked(texts, mood):
    """Args:
        texts: messages for one request.
        mood: the settings of the mood.

    Returns:
        One label for each message.

    Raises:
        Unread: the model gave no clear label for each of them.
    """
    lines = [f"{at}. {json.dumps(text[: mood['letters']], ensure_ascii=False)}" for at, text in enumerate(texts, 1)]
    words = [{"role": "system", "content": mood["prompt"].strip()}, {"role": "user", "content": "\n".join(lines)}]
    body = {"model": mood["model"], "max_tokens": mood["max_tokens"], "messages": words}
    url = remote.setting("OLLAMA_BASE_URL").rstrip("/") + "/chat/completions"
    found = said_by_model(remote.answer_to(url, remote.setting("OLLAMA_API_KEY"), body, mood["seconds"]), mood)
    marks = [found.get(str(at)) for at in range(1, len(texts) + 1)]
    if not {mood["good"], mood["bad"], mood["neutral"]}.issuperset(marks):
        raise remote.Unread("a label is missing")
    return marks


def by_words(text, mood):
    is_good = bool(re.search(mood["praise"], text, re.IGNORECASE))
    is_bad = bool(re.search(mood["correction"], text, re.IGNORECASE))
    if is_good == is_bad:
        return mood["neutral"]
    return mood["good"] if is_good else mood["bad"]


def labels(texts, mood):
    """Args:
        texts: the messages of the operator.
        mood: the settings of the mood.

    Returns:
        One label for each message, and why the model did not read them, or None when it did.
    """
    try:
        starts = range(0, len(texts), mood["batch"])
        return [mark for at in starts for mark in asked(texts[at : at + mood["batch"]], mood)], None
    except remote.Unread as error:
        return [by_words(text, mood) for text in texts], str(error)
