import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime

from walle_grow.git import COMMIT, MOST_BYTES, Unanswered

PAGE = 100
SECONDS = 30
TITLE = 80
MARKS = str.maketrans(dict.fromkeys("[]<>*`|~\\@", " "))
UNFIT = 422
NEXT = 'rel="next"'
ACTS = re.compile(r"media\s*:|://", re.IGNORECASE)


class Refused(Unanswered):
    pass


@dataclass(frozen=True)
class Places:
    """Args:
        site: address in front of every repository.
        owner: repository of the owner, such as name/walle.
        fork: repository of walle.
        main: branch that holds what the owner merged.
        live: branch of the fork that holds the live state.
    """

    site: str
    owner: str
    fork: str
    main: str
    live: str

    def address(self, repository):
        """Args:
            repository: name of a repository.

        Returns:
            Where git finds it.
        """
        return f"{self.site}/{repository}.git"


def places_of(values):
    """Args:
        values: the file that says where everything lies.

    Returns:
        The same places for the box and for the Pi.
    """
    return Places(values["site"], values["owner"], values["fork"], values["main"], values["live"])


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
        closed: Unix time when it was closed or merged, 0 while it is open.
        merge: the commit on the owner's main that brought it, "" when there is none.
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
    closed: float
    merge: str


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
    def __init__(self, api, places, token):
        """Args:
            api: address of the API.
            places: where everything lies.
            token: key of walle's account, or "" to read as anybody.
        """
        self.api = api
        self.places = places
        self.token = token

    def ask(self, path, given=None):
        """Args:
            path: question below the repository of the owner.
            given: what to create there, or None to read.

        Returns:
            The answer, and whether GitHub names a next page of it.

        Raises:
            Refused: GitHub does not take what was given, however often it is asked.
            Unanswered: GitHub did not answer, or not with what was asked for.
        """
        data = None if given is None else json.dumps(given).encode()
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "walle-skill-grow"}
        request = urllib.request.Request(f"{self.api}/repos/{self.places.owner}{path}", data=data, headers=headers)
        if self.token:
            request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(request, timeout=SECONDS) as answer:
                return json.loads(answer.read(MOST_BYTES)), NEXT in (answer.headers["Link"] or "")
        except urllib.error.HTTPError as error:
            kind = Refused if error.code == UNFIT else Unanswered
            raise kind(f"GitHub answers with status {error.code}") from error
        except (OSError, RecursionError, ValueError, http.client.HTTPException) as error:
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
            batch, has_more = self.ask(f"{path}?{query}")
            found += batch
            if not has_more and len(batch) < PAGE:
                return found
            page += 1

    def pulls(self):
        """Returns:
            Every pull request the owner's repository ever had, in the order of their numbers.
        """
        try:
            pulls = {row["number"]: pull_of(row, self.places.fork) for row in self.pages("/pulls", {"state": "all"})}
            is_whole = all(isinstance(pull.number, int) and COMMIT.fullmatch(pull.head) for pull in pulls.values())
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise Unanswered(f"GitHub answers in another form: {error}") from error
        if not is_whole:
            raise Unanswered("GitHub names a pull request without a commit")
        return [pulls[number] for number in sorted(pulls)]

    def runs(self, pull):
        """Args:
            pull: a pull request of walle.

        Returns:
            The runs of the owner's workflows for exactly its newest commit and its branch. The same commit can stand on
            another branch or in a fork of somebody else; what runs for that says nothing about this one.
        """
        query = urllib.parse.urlencode({"head_sha": pull.head, "branch": pull.branch, "event": "pull_request", "per_page": PAGE})
        try:
            rows = self.ask(f"/actions/runs?{query}")[0]["workflow_runs"]
            return [
                Run(row["path"].partition("@")[0], row["run_number"], row["status"], row["conclusion"])
                for row in rows
                if row["head_sha"] == pull.head
                and row["head_branch"] == pull.branch
                and row["event"] == "pull_request"
                and is_same(row["repository"], self.places.owner)
                and is_same(row["head_repository"], self.places.fork)
            ]
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise Unanswered(f"GitHub answers in another form: {error}") from error

    def can_merge(self, pull):
        """Args:
            pull: an open pull request.

        Returns:
            Whether GitHub can merge it into the owner's main, or None when it does not know that yet.
        """
        row = self.ask(f"/pulls/{pull.number}")[0]
        try:
            if not isinstance(row["mergeable"], bool | None):
                raise TypeError("mergeable is neither yes nor no")
            is_known = row["mergeable"] is not None and (row["head"]["sha"], row["base"]["ref"]) == (pull.head, pull.base)
            return row["mergeable"] is True if is_known else None
        except (KeyError, TypeError) as error:
            raise Unanswered(f"GitHub answers in another form: {error}") from error


def moment(said):
    """Args:
        said: a time as GitHub writes it, or None.

    Returns:
        It as Unix time, 0 for none.
    """
    return datetime.fromisoformat(said).timestamp() if said is not None else 0


def is_same(repository, name):
    """Args:
        repository: a repository as GitHub names it, or None when it is gone.
        name: name of a repository.

    Returns:
        Whether it is this one.
    """
    return repository is not None and repository["full_name"].lower() == name.lower()


def is_own(row, fork):
    """Args:
        row: a pull request as GitHub lists it.
        fork: repository of walle.

    Returns:
        Whether it comes from there. Its repository can be gone or have another name by now; then whoever opened it tells
        whose it was, so that what the owner closed stays closed.
    """
    home, who = row["head"]["repo"], row["user"]
    if is_same(home, fork):
        return True
    is_over = home is None or row["state"] == "closed"
    return is_over and who is not None and who["login"].lower() == fork.partition("/")[0].lower()


def pull_of(row, fork):
    """Args:
        row: a pull request as GitHub lists it.
        fork: repository of walle.

    Returns:
        What this program needs of it. While it is open GitHub names a commit for a trial merge, which nobody asked for.
    """
    merge = row["merge_commit_sha"] if row["merged_at"] else ""
    if row["merged_at"] and not COMMIT.fullmatch(merge):
        raise ValueError("a merge without a commit")
    if row["state"] == "closed" and row["closed_at"] is None:
        raise ValueError("closed, but at no time")
    return Pull(
        number=row["number"],
        head=row["head"]["sha"],
        branch=row["head"]["ref"],
        title=plain(row["title"]),
        draft=row["draft"],
        base=row["base"]["ref"],
        state="merged" if row["merged_at"] else row["state"],
        own=is_own(row, fork),
        created=row["created_at"],
        closed=moment(row["closed_at"]),
        merge=merge,
    )


def own_of(pulls, places):
    """Args:
        pulls: pull requests.
        places: where everything lies.

    Returns:
        Those of walle to the owner's main, and every one of walle that was closed, because whoever opened it can send
        it to another branch before.
    """
    return tuple(pull for pull in pulls if pull.own and (pull.base == places.main or pull.state == "closed"))
