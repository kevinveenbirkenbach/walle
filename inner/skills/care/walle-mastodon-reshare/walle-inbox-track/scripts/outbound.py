import json
import re
from pathlib import Path

import triage

RULES = Path("/opt/data/private/outbound-rules.json")
ADDRESS = re.compile(r"[^\s@,;:<>\"]+@[^\s@,;:<>\"]+\.[^\s@,;:<>\"]+")


def load(path: Path) -> dict:
    """Returns:
        The private rules of the operator. Without them every private notice and every mail is held.

    Raises:
        ValueError: The file holds no JSON object.
    """
    rules = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(rules, dict):
        raise ValueError("the private rules are no JSON object")
    return rules


def notice(rules: dict, language: str) -> str:
    """Args:
        rules: the private rules.
        language: the language of the sender, empty when it is not known.

    Returns:
        The fixed notice for the sender of a private message, empty when it must be held.
    """
    if rules.get("fediverse_dm") != "sender_only_notice" or rules.get("allow_dm_quotation") is not False:
        return ""
    translated = triage.REPLIES["notice"]
    if language in translated:
        return translated[language]
    return rules["notice"] if "notice" in rules else ""


def mail(letter: dict, rules: dict) -> dict:
    """Args:
        letter: to, subject, body and confidential.
        rules: the private rules.

    Returns:
        The draft with a visible copy to the operator, or the held letter with the reason.
    """
    copy = rules.get("mail_required_cc")
    if not isinstance(copy, str) or not ADDRESS.fullmatch(copy):
        return letter | {"status": "held", "reason": "the required copy is missing"}
    if letter["confidential"] is not False or triage.category(f"{letter['subject']}\n{letter['body']}") == "sensitive":
        return letter | {"status": "held", "reason": "confidential", "cc": copy}
    if not ADDRESS.fullmatch(letter["to"]) or len(letter["subject"].splitlines()) != 1:
        return letter | {"status": "held", "reason": "invalid address or subject", "cc": copy}
    return letter | {"status": "drafted", "reason": "", "cc": copy}
