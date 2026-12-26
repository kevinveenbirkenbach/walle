from __future__ import annotations

from scripts.household.home.walle_home.policy import MUST_BE_ON
from scripts.household.home.wizard.terminal import Terminal

BEFORE = {"name": "socket", "room": "office", "rule": "ask", "standby": 4}
COLD = {"plugged_in": "freezer", "hot": False}
WATCHED = {"guard": MUST_BE_ON}
KEPT = (
    ("plug", COLD, ("freezer", "no", "no", "3", "yes"), MUST_BE_ON, 4),
    ("plug", COLD | WATCHED, ("Freezer", "no", "no", "3", "yes"), MUST_BE_ON, 4),
    ("plug", COLD | WATCHED, ("aquarium", "no", "no", "3", "yes"), MUST_BE_ON, None),
    ("plug", COLD | WATCHED, ("", "yes"), MUST_BE_ON, None),
    ("plug", COLD | WATCHED, ("fan", "no", "no", "3", "no"), None, None),
    ("plug", COLD, ("fan", "no", "no", "3"), None, None),
    ("lamp", WATCHED, ("yes", "1", "yes"), MUST_BE_ON, 4),
    ("lamp", {}, ("yes", "1"), None, 4),
)


class Owner:
    def __init__(self, *answers: str) -> None:
        """
        Args:
            answers: what the owner types, in order; one too few is an error.
        """
        self.lines: list[str] = []
        self.left = list(answers)

    def read(self, question: str) -> str:
        if not self.left:
            raise AssertionError(f"nobody answers: {question}")
        answer = self.left.pop(0)
        self.lines.append(f"{question}{answer}")
        return answer

    def terminal(self) -> Terminal:
        return Terminal(self.read, self.read, self.lines.append)
