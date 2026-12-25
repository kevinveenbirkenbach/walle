import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from walle_grow.git import COMMIT, MOST_BYTES, Unanswered

PAGE = 100
SECONDS = 30
TITLE = 80
MARKS = str.maketrans(dict.fromkeys("[]<>*`|~\\@", " "))
UNFIT = 422
ACTS = re.compile(r"media\s*:|://", re.IGNORECASE)


class Refused(Unanswered):
    pass


@dataclass(frozen=True)
class Pull:
    """Args:
        number: number of the pull request.
        head: its newest commit.
        branch: its branch in the fork.
        title: its title, short and without control characters.
        draft: whether it is marked as not finished.
        base: branch of the owner it goes to.
        state: open, closed or merged.
        own: whether it comes from walle's fork.
        created: when it was opened, in UTC.
    """

    number: int
    head: str
    branch: str
    title: str
    draft: bool
    base: str
    state: str
    own: bool
    created: str


@dataclass(frozen=True)
class Run:
    """Args:
        path: file of the workflow.
        number: count of its runs.
        status: completed, or what it still does.
        conclusion: how it ended.
    """

    path: str
    number: int
    status: str
    conclusion: str | None


def plain(text):
    """Args:
        text: text somebody wrote on GitHub.

    Returns:
        It as one short line that a terminal and a chat show as it is: no link, no mention, no attachment.
    """
    seen = "".join(each if each.isprintable() else " " for each in text).translate(MARKS)
    line = " ".join(ACTS.sub(" ", " ".join(seen.split())).split())
    return line if len(line) <= TITLE else f"{line[: TITLE - 1]}…"


class Github:
    def __init__(self, api, owner, token):
        """Args:
            api: address of the API.
            owner: repository of the owner, such as name/walle.
            token: key of walle's account, or "" to read as anybody.
        """
        self.api = api
        self.owner = owner
        self.token = token

    def ask(self, path, given=None):
        """Args:
            path: question below the repository of the owner.
            given: what to create there, or None to read.

        Returns:
            The answer.

        Raises:
            Refused: GitHub does not take what was given, however often it is asked.
            Unanswered: GitHub did not answer, or not with what was asked for.
        """
        data = None if given is None else json.dumps(given).encode()
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "walle-skill-grow"}
        request = urllib.request.Request(f"{self.api}/repos/{self.owner}{path}", data=data, headers=headers)
        if self.token:
            request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(request, timeout=SECONDS) as answer:
                return json.loads(answer.read(MOST_BYTES))
        except urllib.error.HTTPError as error:
            kind = Refused if error.code == UNFIT else Unanswered
            raise kind(f"GitHub answers with status {error.code}") from error
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise Unanswered(f"GitHub does not answer: {error}") from error

    def pages(self, path, values):
        """Args:
            path: a list below the repository of the owner.
            values: what to filter it by.

        Returns:
            Every entry of all its pages.
        """
        found, page = [], 1
        while True:
            query = urllib.parse.urlencode({**values, "per_page": PAGE, "page": page})
            batch = self.ask(f"{path}?{query}")
            found += batch
            if len(batch) < PAGE:
                return found
            page += 1

    def pulls(self, fork, state):
        """Args:
            fork: repository of walle.
            state: open, or all to see the closed ones, too.

        Returns:
            The pull requests of the owner's repository in the order of their numbers.
        """
        try:
            pulls = {row["number"]: pull_of(row, fork) for row in self.pages("/pulls", {"state": state})}
        except (KeyError, TypeError) as error:
            raise Unanswered(f"GitHub answers in another form: {error}") from error
        if not all(isinstance(pull.number, int) and COMMIT.fullmatch(pull.head) for pull in pulls.values()):
            raise Unanswered("GitHub names a pull request without a commit")
        return [pulls[number] for number in sorted(pulls)]

    def runs(self, head):
        """Args:
            head: a commit.

        Returns:
            The runs of the owner's workflows for a pull request with exactly this newest commit.
        """
        query = urllib.parse.urlencode({"head_sha": head, "event": "pull_request", "per_page": PAGE})
        try:
            rows = self.ask(f"/actions/runs?{query}")["workflow_runs"]
            return [
                Run(row["path"].partition("@")[0], row["run_number"], row["status"], row["conclusion"])
                for row in rows
                if row["head_sha"] == head
                and row["event"] == "pull_request"
                and row["repository"]["full_name"].lower() == self.owner.lower()
            ]
        except (AttributeError, KeyError, TypeError) as error:
            raise Unanswered(f"GitHub answers in another form: {error}") from error


def pull_of(row, fork):
    """Args:
        row: a pull request as GitHub lists it.
        fork: repository of walle.

    Returns:
        What this program needs of it. GitHub names no repository when the one it came from is gone.
    """
    home = row["head"]["repo"]
    return Pull(
        number=row["number"],
        head=row["head"]["sha"],
        branch=row["head"]["ref"],
        title=plain(row["title"]),
        draft=row["draft"],
        base=row["base"]["ref"],
        state="merged" if row["merged_at"] else row["state"],
        own=home is not None and home["full_name"].lower() == fork.lower(),
        created=row["created_at"],
    )
