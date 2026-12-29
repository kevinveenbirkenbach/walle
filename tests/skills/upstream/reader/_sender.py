import json


class Sender:
    def __init__(self, start):
        """Args:
            start: starts the reader for a commit and gives back the running program.
        """
        self.start = start
        self.opened = {}

    def may_go(self, commit):
        """Args:
            commit: newest commit of a change.

        Returns:
            The sentence for the pull request, or "" when it must stay. Anything but a clear go is a no.
        """
        run = self.start(commit)
        said, _ = run.communicate(timeout=60)
        if run.returncode:
            return ""
        answer = json.loads(said)
        return answer["text"] if answer["verdict"] == "go" else ""

    def send(self, name, commit):
        """Args:
            name: original and branch.
            commit: newest commit of what walle wants to give back.
        """
        sentence = self.may_go(commit)
        if sentence and self.may_go(commit) == sentence:
            self.opened[name] = (commit, sentence)
