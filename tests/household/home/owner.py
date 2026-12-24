from __future__ import annotations

from scripts.household.home.wizard.terminal import Terminal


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
