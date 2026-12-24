from __future__ import annotations

import getpass
import sys
from collections.abc import Callable, Sequence


class Stop(RuntimeError):
    pass


def plain(text: str) -> str:
    """
    Args:
        text: it may hold a name that a device in the network gave itself.

    Returns:
        The same without anything that moves the cursor or colours the terminal.
    """
    return "".join(sign if sign.isprintable() else " " for sign in text)


class Terminal:
    def __init__(
        self,
        read: Callable[[str], str],
        hide: Callable[[str], str],
        write: Callable[[str], object],
    ) -> None:
        """
        Args:
            read: asks one question and returns the line.
            hide: the same without showing what is typed.
            write: prints one line.
        """
        self._read = lambda question: read(plain(question))
        self._hide = lambda question: hide(plain(question))
        self._write = lambda line: write(plain(line))

    def tell(self, *lines: str) -> None:
        for line in lines:
            self._write(line)

    def step(self, title: str) -> None:
        self._write("")
        self._write(f"=== {title} ===")

    def text(self, question: str) -> str:
        """
        Args:
            question: what to ask.

        Returns:
            A line that is not empty.
        """
        while not (answer := self._read(f"{question} ").strip()):
            self._write("Please type something.")
        return answer

    def maybe(self, question: str) -> str:
        return self._read(f"{question} ").strip()

    def secret(self, question: str) -> str:
        """
        Args:
            question: what to ask.

        Returns:
            What was typed; it was not shown.

        Raises:
            Stop: nothing was typed.
        """
        if not (answer := self._hide(f"{question} ").strip()):
            raise Stop("nothing was typed")
        return answer

    def yes(self, question: str) -> bool:
        while True:
            answer = self._read(f"{question} (yes/no) ").strip().lower()
            if answer in ("yes", "y", "no", "n"):
                return answer.startswith("y")
            self._write("Please type yes or no.")

    def choose(self, question: str, options: Sequence[str]) -> int:
        """
        Args:
            question: what to ask.
            options: one line for each choice.

        Returns:
            The index of the chosen one.
        """
        self._write(question)
        for number, option in enumerate(options, 1):
            self._write(f"  {number}  {option}")
        while True:
            answer = self._read(f"Number (1 to {len(options)}): ").strip()
            if answer.isdecimal() and 1 <= int(answer) <= len(options):
                return int(answer) - 1
            self._write("Please type one of the numbers.")


def real() -> Terminal:
    """
    Returns:
        The terminal the wizard was started in.

    Raises:
        Stop: there is none.
    """
    if not sys.stdin.isatty():
        raise Stop("the wizard needs a terminal to ask you questions")
    return Terminal(input, getpass.getpass, print)
