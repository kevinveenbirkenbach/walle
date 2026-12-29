import re
import shutil

from .github import SITE
from .shell import ENDED, NOTHING, Refused, run

COMMIT = re.compile(r"[0-9a-f]{40}")
REMOTE = "upstream"
FORK, ORIGINAL = f"refs/remotes/{REMOTE}/fork/", f"refs/remotes/{REMOTE}/original/"
ORIGINAL_TAGS, ORIGINAL_PULLS = "refs/original-tags/", "refs/original-pulls/"
THEIRS = f"{ORIGINAL}main"
LOGIN = ("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential")
FIELD, RECORD = "\x00", "\x01"
PLAIN = ("--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/")
NO = CONFLICT = 1
YES_OR_NO = (0, 1)


class Clone:
    def __init__(self, folder, slug, facts):
        self.folder = folder / f"{slug.replace('/', '__')}.git"
        self.fork = SITE + slug
        self.facts = facts
        self.owner = facts.owner

    def git(self, *args):
        return run(["git", *args], self.folder, NOTHING, ENDED)

    def answer(self, *args):
        """
        Args:
            args: A question to git that it answers with its exit code.
        """
        return run(["git", *args], self.folder, NOTHING, YES_OR_NO)

    def lines(self, *args):
        return self.parts("\n", *args)

    def parts(self, end, *args):
        """
        Args:
            end: What stands behind each part of the answer.
            args: A command of git.
        """
        return [part for part in self.git(*args).stdout.split(end) if part]

    def refresh(self):
        try:
            self.fetch()
        except Refused as error:
            if error.status:
                raise
            shutil.rmtree(self.folder)
            self.fetch()

    def fetch(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        if not (self.folder / "HEAD").exists():
            self.git("init", "--quiet", "--bare")
        self.git("config", f"remote.{REMOTE}.url", self.fork)
        for lock in self.folder.rglob("*.lock"):
            lock.unlink()
        fetch = (*LOGIN, "fetch", "--quiet", "--prune", "--no-tags", "--force")
        self.git(*fetch, self.fork, f"refs/heads/*:{FORK}*")
        self.git(*fetch, SITE + self.facts.original, self.trunk, f"refs/tags/*:{ORIGINAL_TAGS}*")

    @property
    def trunk(self):
        return f"refs/heads/{self.facts.trunk}:{THEIRS}"

    def only_grew(self):
        """
        Returns:
            Whether the original still has everything it had at the last look, asked there now.
        """
        before = self.known(THEIRS)
        self.git(*LOGIN, "fetch", "--quiet", "--no-tags", "--force", SITE + self.facts.original, self.trunk)
        return self.holds(THEIRS, before)

    def fetch_pulls(self, numbers):
        """
        Args:
            numbers: Pull requests at the original. GitHub keeps their commits when the branch is long gone.
        """
        if numbers:
            wanted = [f"refs/pull/{number}/head:{ORIGINAL_PULLS}{number}" for number in numbers]
            self.git(*LOGIN, "fetch", "--quiet", "--no-tags", "--force", SITE + self.facts.original, *wanted)

    def heads(self):
        rows = self.lines("for-each-ref", "--format=%(objectname) %(refname)", FORK)
        return {name.removeprefix(FORK): commit for commit, name in (row.split(" ", 1) for row in rows)}

    def known(self, name):
        done = self.answer("rev-parse", "--verify", "--quiet", f"{name}^{{commit}}")
        return None if done.returncode == NO else done.stdout.strip()

    def commit_of(self, version):
        """
        Args:
            version: What an inventory names.

        Returns:
            The commit, None when it is no full one or nobody has it any more.
        """
        if not COMMIT.fullmatch(version):
            return None
        if not self.known(version):
            try:
                self.git(*LOGIN, "fetch", "--quiet", "--no-tags", self.fork, version)
            except Refused:
                return None
        return self.known(version)

    def holds(self, outer, inner):
        return self.answer("merge-base", "--is-ancestor", inner, outer).returncode != NO

    def count(self, *revisions):
        return int(self.git("rev-list", "--count", *revisions).stdout)

    def merged(self, ours, theirs):
        """
        Args:
            ours: The commit of the fork.
            theirs: The commit of the original.

        Returns:
            One commit that holds both, None when they contradict each other.
        """
        if self.holds(theirs, ours):
            return theirs
        tree = self.answer("merge-tree", "--write-tree", "--no-messages", ours, theirs)
        if tree.returncode == CONFLICT:
            return None
        seconds = self.git("log", "-1", "--format=%ct", theirs).stdout.strip()
        person = f"{self.owner} <{self.owner}@users.noreply.github.com> {seconds} +0000"
        rows = [
            f"tree {tree.stdout.strip()}",
            f"parent {ours}",
            f"parent {theirs}",
            f"author {person}",
            f"committer {person}",
            "",
            f"Merge the news of {self.facts.original}",
            "",
        ]
        command = ["git", "hash-object", "-t", "commit", "-w", "--stdin"]
        return run(command, self.folder, "\n".join(rows), ENDED).stdout.strip()

    def files(self, head):
        return self.parts(FIELD, "diff", "--name-only", "-z", "--no-renames", f"{THEIRS}...{head}")

    def commits(self, head, merged):
        """
        Args:
            head: The newest commit of a change.
            merged: The pull requests the original has merged already, maybe as one new commit.

        Returns:
            Subject and text of its new commits, the oldest first; its merges only when it has nothing else.
        """
        new = (head, "--not", THEIRS, *(f"{ORIGINAL_PULLS}{number}" for number in merged))
        log = ("log", "--reverse", "--format=%s%x00%b%x01")
        found = self.parts(RECORD, *log, "--no-merges", *new)
        rows = found if any(map(str.strip, found)) else self.parts(RECORD, *log, *new)
        return [tuple(part.strip() for part in row.split(FIELD)) for row in rows if row.strip()]

    def whole(self, head):
        """
        Args:
            head: The newest commit of a change.

        Returns:
            A name for everything it changes, the same however many commits it takes.
        """
        difference = self.git("diff", "--binary", *PLAIN, f"{THEIRS}...{head}").stdout
        return run(["git", "patch-id", "--stable"], self.folder, difference, ENDED).stdout.split(" ")[0]

    def repeats(self, head, number):
        """
        Args:
            head: The newest commit of a change.
            number: A pull request at the original.

        Returns:
            Whether the change holds one of its commits, also a copy of one, or changes the same as a whole.
        """
        other, whole = f"{ORIGINAL_PULLS}{number}", self.whole(head)
        rest = self.count("--cherry-pick", "--right-only", f"{other}...{head}", "--not", THEIRS)
        return rest < self.count(head, "--not", THEIRS) or (whole != NOTHING and whole == self.whole(other))

    def writing(self, head):
        return self.lines("rev-list", "--header", f"{THEIRS}..{head}")

    def names(self, head):
        return self.parts(FIELD, "log", "-m", "--format=", "--name-only", "-z", "--no-renames", f"{THEIRS}..{head}")

    def patch(self, head):
        return self.lines("log", "--cc", "--unified=0", "--format=", *PLAIN, f"{THEIRS}..{head}")

    def has_both(self, head, commit, release):
        """
        Args:
            head: The newest commit of a finished change.
            commit: What it became at the original.
            release: A release of the original.

        Returns:
            Whether both are known and that release holds the change.
        """
        return bool(self.known(head) and self.known(commit)) and self.holds(release, commit)

    def loses(self, commit, held):
        """
        Args:
            commit: What runs at home.
            held: The commits the original already has in some form.

        Returns:
            Whether something would be lost without that commit, also what only a merge added.
        """
        own = (commit, "--not", *held)
        if self.count("--no-merges", *own):
            return True
        return bool(self.lines("log", "--merges", "--cc", "--unified=0", "--format=", *PLAIN, *own))

    def push(self, commit, branch):
        """
        Args:
            commit: News of the original, on top of the fork. Everybody can read both already, so only the commit that
                joins them may be new. The guard in this clone compares with the fork alone and would stop the news for
                a word the original has published, so git does not ask it here.
            branch: The branch of the fork it goes to.
        """
        if self.count(commit, "--not", THEIRS, f"--glob={FORK}*") > 1:
            raise Refused("nothing was sent, because the news holds commits that are on no branch of GitHub", 0)
        self.git(*LOGIN, "push", "--quiet", "--no-verify", REMOTE, f"{commit}:refs/heads/{branch}")
        self.git("update-ref", FORK + branch, commit)

    def put(self, commit, branch):
        """
        Args:
            commit: A commit this program has judged.
            branch: A branch only this program moves. It is replaced when it still stands where the last look saw it.
        """
        before = self.known(FORK + branch) or ""
        lease = f"--force-with-lease=refs/heads/{branch}:{before}"
        self.git(*LOGIN, "push", "--quiet", lease, REMOTE, f"{commit}:refs/heads/{branch}")
        self.git("update-ref", FORK + branch, commit)

    def delete(self, branches):
        """
        Args:
            branches: The branches that go, all or none, and the commit where each has to stand.
        """
        leases = [f"--force-with-lease=refs/heads/{branch}:{commit}" for branch, commit in branches.items()]
        self.git(*LOGIN, "push", "--quiet", "--atomic", *leases, REMOTE, *(f":refs/heads/{branch}" for branch in branches))
        for branch in branches:
            self.git("update-ref", "-d", FORK + branch)

    def now_at(self, branch):
        rows = self.lines(*LOGIN, "ls-remote", self.fork, f"refs/heads/{branch}")
        return rows[0].split("\t")[0] if rows else None
