import json
import re
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlencode

from ..rules import verdict
from .shell import ENDED, NOTHING, CutOff, Refused, run

SITE = "https://github.com/"
PAGE_SIZE = 100
GONE = 404
DATE = re.compile(r"^date:\s*(\S.*?)\s*$", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class Facts:
    owner: str
    original: str
    trunk: str
    main: str


class GitHub:
    def __init__(self, folder, judge):
        """
        Args:
            folder: Where gh runs.
            judge: Names the private values in a list of texts, before any of them is sent.
        """
        self.folder = folder
        self.judge = judge

    def ask(self, path):
        return json.loads(run(["gh", "api", path], self.folder, NOTHING, ENDED).stdout)

    def send(self, method, path, fields):
        places = self.judge([*fields.values()])
        if places:
            raise Refused(f"nothing was sent, because it holds something private: {'; '.join(places)}", 0)
        command = ["gh", "api", "--method", method, path, "--input", "-"]
        return json.loads(run(command, self.folder, json.dumps(fields), ENDED).stdout)

    def ask_or_none(self, path):
        try:
            return self.ask(path)
        except Refused as error:
            if error.status != GONE:
                raise
            return None

    def pages(self, path, asked, rows_of):
        """
        Args:
            path: A list GitHub gives page by page.
            asked: What narrows the list down.
            rows_of: Takes the rows out of one answer.
        """
        found, page = [], 1
        while True:
            batch = rows_of(self.ask(f"{path}?{urlencode({**asked, 'per_page': PAGE_SIZE, 'page': page})}"))
            found += batch
            if len(batch) < PAGE_SIZE:
                return found
            page += 1

    def clock(self):
        """
        Returns:
            The time GitHub writes on its answers, so that a wrong clock at home changes nothing.
        """
        answer = run(["gh", "api", "--include", "rate_limit"], self.folder, NOTHING, ENDED).stdout
        found = DATE.search(answer)
        if not found:
            raise CutOff("GitHub did not say what time it is")
        return parsedate_to_datetime(found[1])

    def facts(self, slug):
        """
        Args:
            slug: Owner and name of a repository.

        Returns:
            What GitHub says about this fork, None when it is no fork.
        """
        answer = self.ask(f"repos/{slug}")
        if not answer["fork"]:
            return None
        parent = answer["parent"]
        return Facts(answer["owner"]["login"], parent["full_name"], parent["default_branch"], answer["default_branch"])

    def checks(self, slug, commit):
        """
        Args:
            slug: Owner and name of a fork.
            commit: The whole name of a commit.

        Returns:
            The verdict on it. Only the list of workflows shows one that failed at its start: it has no check.
        """
        base = f"repos/{slug}/commits/{commit}"
        return verdict(
            self.pages(f"repos/{slug}/actions/runs", {"head_sha": commit}, lambda answer: answer["workflow_runs"]),
            self.pages(f"{base}/check-runs", {}, lambda answer: answer["check_runs"]),
            self.pages(f"{base}/status", {}, lambda answer: answer["statuses"]),
        )

    def pulls(self, repository, owner, branch):
        """
        Args:
            repository: Where the pull requests stand.
            owner: The account the branch belongs to.
            branch: The name of the branch.

        Returns:
            Every pull request that branch ever had there, the newest first.
        """
        head = quote(f"{owner}:{branch}", safe="")
        found = self.ask(f"repos/{repository}/pulls?state=all&head={head}&per_page={PAGE_SIZE}")
        return sorted(found, key=lambda pull: pull["number"], reverse=True)

    def pulls_of(self, repository, account):
        """
        Args:
            repository: Where the pull requests stand.
            account: Who opened them.

        Returns:
            Every pull request of that account there, whatever its branch was called. GitHub keeps them as issues.
        """
        asked = {"creator": account, "state": "all"}
        issues = self.pages(f"repos/{repository}/issues", asked, lambda answer: answer)
        return [issue for issue in issues if "pull_request" in issue]

    def pull(self, repository, number):
        return self.ask(f"repos/{repository}/pulls/{number}")

    def release(self, repository):
        answer = self.ask_or_none(f"repos/{repository}/releases/latest")
        return answer["tag_name"] if answer else None

    def open(self, repository, fields):
        return self.send("POST", f"repos/{repository}/pulls", fields)

    def retext(self, repository, number, fields):
        return self.send("PATCH", f"repos/{repository}/pulls/{number}", fields)
