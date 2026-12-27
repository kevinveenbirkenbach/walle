import json
import subprocess

from ..problem import Refused

LIMIT = 120


class Vault:
    def __init__(self, command, stage):
        """Args:
            command: the command that opens the door to the vault.
            stage: practice or real. Entries of the other stage are out of reach.
        """
        self.command = command
        self.stage = stage

    def entry(self, name):
        return f"Wallet/{self.stage}-{name}"

    def ask(self, **request):
        """Args:
            request: what the door shall do. It goes through a pipe, never into an argument.

        Returns:
            The answer of the door.
        """
        try:
            done = subprocess.run(
                self.command, input=json.dumps(request).encode(), capture_output=True, timeout=LIMIT, check=False
            )
            answer = json.loads(done.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            raise Refused("The vault does not answer. Nothing was changed.") from None
        if "error" in answer:
            raise Refused(f"The vault refuses: {answer['error']}")
        return answer

    def prepare(self):
        self.ask(do="prepare")

    def read(self, name):
        """Args:
            name: such as bitcoin-words.

        Returns:
            The value, or None when the vault is open and holds no such entry.
        """
        return self.ask(do="read", entry=self.entry(name))["value"]

    def add(self, name, value):
        self.ask(do="add", entry=self.entry(name), value=value)

    def put(self, name, value):
        self.ask(do="put", entry=self.entry(name), value=value)
