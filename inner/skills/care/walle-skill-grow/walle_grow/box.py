import base64
import time

from walle_grow.git import GitError, Unanswered
from walle_grow.github import Refused
from walle_grow.judge import MODEL
from walle_grow.state import LARGEST_STORE, OWNERS, Wish, bring

BRANCHES = "refs/heads/"
FORKS = "refs/fork"
A_DAY = 5
DAY_SECONDS = 86400
BETWEEN = 1
QUIET_AT = "@\u200b"
LONGEST_TITLE = 200
LONGEST_TEXT = 60000


def make_room(git, places):
    """Args:
        git: repository of the job.
        places: where everything lies.

    Returns:
        Nothing; a repository that is full begins anew, at most once a day.
    """
    born = (git.folder / "HEAD").stat().st_mtime
    if git.weight() > LARGEST_STORE and time.time() - born > DAY_SECONDS:
        git.renew(places.address(places.owner), {f"{BRANCHES}{places.main}": OWNERS})


class Fork:
    def __init__(self, git, places, token):
        """Args:
            git: repository to work in.
            places: where everything lies.
            token: key of walle's account.
        """
        coded = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
        self.key = {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"http.{places.site}/.extraHeader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {coded}",
        }
        self.git = git
        self.places = places
        self.address = places.address(places.fork)
        self.account = places.fork.partition("/")[0]

    def heads(self):
        """Returns:
            Every branch of the fork with its newest commit. None of them is fetched for that.
        """
        there = self.git.heads(self.address, f"{BRANCHES}*")
        return {name.removeprefix(BRANCHES): commit for name, commit in there.items() if name.startswith(BRANCHES)}

    def bring(self, branch, head):
        """Args:
            branch: name of a branch.
            head: its newest commit.

        Raises:
            GitError: the commit does not come.
        """
        if self.git.holds("cat-file", "-e", head):
            return
        reason = bring(self.git, self.address, Wish(f"{BRANCHES}{branch}", f"{FORKS}/{head}", head, LARGEST_STORE))
        if reason:
            raise GitError(reason.text)

    def follow_main(self, main):
        """Args:
            main: newest commit of the owner's main.

        Raises:
            GitError: the fork's main holds commits of its own, which must not get lost.
        """
        self.git.raw("push", "--quiet", self.address, f"{main}:{BRANCHES}{self.places.main}", extra=self.key)

    def show_live(self, commit, heads):
        """Args:
            commit: the live state.
            heads: branches of the fork.

        Raises:
            GitError: the branch moved meanwhile, or the fork did not take it.
        """
        name = f"{BRANCHES}{self.places.live}"
        lease = f"--force-with-lease={name}:{heads.get(self.places.live, '')}"
        self.git.raw("push", "--quiet", lease, self.address, f"{commit}:{name}", extra=self.key)


def quiet(text, most):
    """Args:
        text: text somebody wrote.
        most: how long it may be.

    Returns:
        It, cut there, with every @ made so that it calls nobody.
    """
    return text.replace("@", QUIET_AT)[:most]


def message_of(git, main, branch, head):
    """Args:
        git: repository that holds the commits.
        main: newest commit of the owner's main.
        branch: name of a branch.
        head: its newest commit.

    Returns:
        Title and text of its pull request, made from its commits, with one line that an AI made it. An @ in them
        calls nobody.

    Raises:
        GitError: its commits say nothing.
    """
    said = git.text("log", "-z", "--reverse", "--no-merges", "--format=%B", f"{main}..{head}")
    messages = [message.strip() for message in said.split("\0") if message.strip()]
    if not messages:
        raise GitError(f"the commits of {branch} say nothing, so its pull request would have no title")
    title, _, rest = messages[0].partition("\n")
    models = sorted({model.strip() for message in messages for model in MODEL.findall(message)})
    maker = ", ".join(models) if models else "its commits do not say which one"
    text = "\n\n".join([rest.strip(), *messages[1:]]).strip()
    made = f"An AI made this change: {quiet(maker, LONGEST_TITLE)}. A program opened this pull request."
    return quiet(title, LONGEST_TITLE), f"{quiet(text, LONGEST_TEXT)}\n\n{made}".strip()


def missing(places, pulls, heads):
    """Args:
        places: where everything lies.
        pulls: every pull request there is or was.
        heads: branches of the fork.

    Returns:
        Branches whose name and whose commit never had a pull request.
    """
    known = {places.main, places.live, *(pull.branch for pull in pulls if pull.own)}
    had = {pull.head for pull in pulls if pull.own}
    return [branch for branch, head in sorted(heads.items()) if branch not in known and head not in had]


def open_pulls(fork, github, main, heads, day):
    """Args:
        fork: walle's repository.
        github: the public pages, opened with walle's key.
        main: newest commit of the owner's main.
        heads: branches of the fork.
        day: today in UTC.

    Raises:
        GitError: a branch got no pull request because it says nothing, does not come or GitHub never takes it; every
            other one got its own.
        Unanswered: GitHub wants no more questions, so the job asks nothing more until its next run.
    """
    pulls = github.pulls(fork.places.fork, "all")
    left = A_DAY - sum(pull.own and pull.created.startswith(day) for pull in pulls)
    problems = []
    for branch in missing(fork.places, pulls, heads):
        if left <= 0:
            break
        try:
            fork.bring(branch, heads[branch])
            if not fork.git.text("rev-list", "--no-merges", "-1", f"{main}..{heads[branch]}"):
                continue
            title, text = message_of(fork.git, main, branch, heads[branch])
        except GitError as error:
            problems.append(f"{branch}: {error}")
            continue
        ask = {"title": title, "body": text, "head": f"{fork.account}:{branch}", "base": fork.places.main}
        try:
            github.ask("/pulls", ask)
            left -= 1
        except Refused as error:
            problems.append(f"{branch}: {error}")
        time.sleep(BETWEEN)
    if problems:
        raise GitError("; ".join(problems))


def work(fork, github, state, day):
    """Args:
        fork: walle's repository.
        github: the public pages, opened with walle's key.
        state: the live state as built.
        day: today in UTC.

    Returns:
        What went wrong. Each step goes on without the others.
    """
    heads = fork.heads()
    steps = (
        lambda: fork.follow_main(state.main),
        lambda: fork.show_live(state.commit, heads),
        lambda: open_pulls(fork, github, state.main, heads, day),
    )
    problems = []
    for step in steps:
        try:
            step()
        except (GitError, Unanswered) as error:
            problems.append(str(error))
    return problems
