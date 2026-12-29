# 015: Upstream

walle improves a role in his own fork, runs it at home for a day, and nothing goes wrong. The next morning the original has a pull request with that change. Nobody had to remember it, and no AI decided it.

## Why

A fork that is never sent back helps one home and grows old. Sending by hand is forgotten, and sending too early gives other people a fault that one day at home would have shown.

## Decisions

The first four are the owner's. All others are proposals until this requirement is merged.

| Question | Decision | Taken by |
| --- | --- | --- |
| Who sends? | A script without AI. walle works in forks of the official roles. | the owner, 23 December 2026 |
| When? | "after one day at home without a fault" | the owner, 4f9b8ae3a8ae3e6f |
| How does it start? | As a routine in walle's own system, and by hand. | the owner, 4f9b8ae3a8ae3e6f |
| Who accepts? | The owner, every pull request himself, one by one. | the owner, 2eb788c142e3fe68 |
| Where do the forks come from? | From walle's inventory: `applications.<role>.source` with `url` and `version`, the form of requirement 046 in core. Core and the skills collection stand in a small file of the same form. | proposal |
| Which branch is a change? | Every branch of the fork except the main one, `home` and those that begin with `upstream-news/` or `upstream-send/`. `home` is where walle joins several changes to run them together. | proposal |
| Which branch does the original see? | `upstream-send/<name>`, a branch only the program moves, and only to a commit it has judged. When walle wrote his branch anew, for example to take a private word out, this one branch is replaced too, but only while it stands where the program left it. | proposal |
| How is a day at home known? | Nothing noted it, so a deploy writes its start and its end into one list, for the roles it names. The day counts from the first green deploy that holds the change, without a gap. | proposal |
| What does a fault do? | The day starts again at the fault. A fault is reported with one command. A red deploy, one that never ended and a damaged line of the list count as one by themselves. | proposal |
| Which clock counts? | GitHub's, which every answer names. When a line of the list was written while the clock at home stood back, the next line that fits says until when it can have happened. | proposal |
| How long is a day for the limit of five? | 23 hours, counted from each opening. A full 24 would let the daily run open something only every second day, because it opens a few minutes after its start. | proposal |
| How is a change the original closed known again? | By its commits, by what they change and by what the whole branch changes. The closed pull requests of walle's account at the original are asked for in every run. | proposal |
| What reads for private values? | The guard of [012](../system/012-names-stay-private.md), in walle's push and again in this program. What it learned here, it knows in both places. | proposal |
| How does news of the original arrive? | On a branch of its own in the fork. The main branch moves forward once the checks there are green. | proposal |
| When does the inventory go back to the original? | When the newest release holds everything that runs at home, also what only a merge there added. Otherwise walle would lose the changes that still wait. | proposal |
| Who reads a change before it goes? | A model of another maker, as [020](../system/020-second-reader.md) says: the last step of `steps/gates.py`, behind the check for private values and before the first push. What is quick is asked again after it. | the owner, 320111b5c486359b; its place is a proposal |
| What does a failure of GitHub do? | The run ends and says so. GitHub itself is the memory, so the next run goes on where this one stopped. | proposal |

## Approach

```mermaid
flowchart LR
    inv["walle's inventory<br>and the small file"] --> run["make upstream"]
    list["deploys and faults"] --> run
    run -- "news, when green" --> main["main branch of the fork"]
    run -- "green, one day,<br>no fault, nothing private" --> pull["pull request<br>at the original"]
    pull -- "the owner merges" --> release["release of the original"]
    release --> back["inventory names the original,<br>branch in the fork is deleted"]
```

The skill [walle-upstream-send](../../../inner/skills/care/walle-skill-grow/walle-upstream-send/SKILL.md) holds the program and the steps for walle. [For the owner](../../guide/growing/upstream.md) and [for developers](../../../inner/skills/care/walle-skill-grow/walle-upstream-send/README.md) there is one page each.

## Acceptance criteria

Each one is proved by a test below `tests/skills/care/upstream`. A box is ticked when the named test is green.

### News of the original

- [x] News without a conflict reaches the fork's main branch, and only after its checks on exactly that commit are green (`test_news.py`).
- [x] Red news stays outside the main branch and is reported once (`test_news.py`).
- [x] A conflict is one task, however many runs see it (`test_news.py`).
- [x] A main branch that was renamed at the original is followed (`test_news.py`).

### Opening

- [x] A change is opened when all its checks are green on exactly its newest commit, it ran at home for at least 24 hours, no fault was reported in that time and it holds no private value (`test_opening.py`).
- [x] Each of these four alone, when broken, keeps it closed: a red, running or missing check; 23 hours and 59 minutes; a fault; a private word, address or key (`test_opening.py`, `test_private.py`).
- [x] A change of a workflow file is reported and never sent (`test_opening.py`).
- [x] Without a clear yes of the second reader nothing is opened or updated, also when that reader is missing, late or strange, or when something changes while it reads (`test_second_reader.py`).
- [x] At most five pull requests are opened on one day, and one per role stands open at a time (`test_opening.py`).
- [x] A new commit on the branch gets into the same pull request once it has passed the same rules, with a new text and without a second pull request. A private value or a workflow file in it is reported by the next run, without waiting for the day at home (`test_opening.py`, `test_private.py`).
- [x] Title and text come from the commits and name the change, the test, measured numbers if there are some, and that an AI made it and another one read it (`test_opening.py`).

### Afterwards

- [x] A merged change whose release is out puts the inventory back to that release and then deletes the branch. Before it deletes, it asks GitHub whether the pull request is merged (`test_finish.py`).
- [x] A merged change without a release, or with newer commits on its branch, keeps its branch (`test_finish.py`).
- [x] The inventory stays at the fork while something at home is in no release (`test_finish.py`).
- [x] A change that was closed without a merge is named once and never opened again (`test_finish.py`, `test_sent_branch.py`).

### Every run

- [x] A second run right after the first changes nothing and says nothing (`test_whole_way.py`).
- [x] A program that was killed in the middle is finished by the next run, without a second pull request (`test_whole_way.py`).
- [x] Of two runs at once only one works (`test_every_run.py`).
- [x] A cut connection, "too many requests" and a login of `gh` that ended stop the run with a message, and nothing is half done (`test_whole_way.py`).
- [x] An inventory that names a commit nobody has any more is one task, and nothing of that role is sent (`test_every_run.py`).
- [x] `make upstream DRY=1` prints what would happen and changes nothing (`test_every_run.py`, `test_at_home.py`).
- [x] The switch of the owner stops everything (`test_every_run.py`).
- [x] No run moves a branch or a tag of the original, or overwrites history in a fork outside `upstream-send/`. The only calls that write open a pull request or change its title and text (`bench.py`, in every run of a test).

### Report

- [x] Without news it prints nothing. Otherwise it is one short message in German with links (`test_whole_way.py`).
- [x] One line of state says how many forks there are, how far they are ahead and behind, and what waits for the owner (`test_whole_way.py`).

### The fifteen rules

- [x] 1. The finished title and the finished text pass the guard before every POST and PATCH, right before that the branch, its commits and its checks are asked once more, and a listed phrase is found across a line break and several spaces in a title, a message and a file (`test_private.py`).
- [x] 2. A network card or a home address is found at the start and the end of a word, as a key in YAML, behind a word and a colon and inside an address with a path, a home address also as IPv6. The escapes of web addresses, HTML and JSON hide neither. Only a slash and 0 to 32 at the end of the word make an address harmless (`test_private.py`).
- [x] 3. The five of a day are counted at each opening. A run across midnight and a wrong clock at home open no sixth (`test_opening.py`, `test_at_home.py`, `test_whole_way.py`).
- [x] 4. Green means that GitHub Actions ran on exactly this commit and every run ended with success. A run that failed at its start, a run that was skipped as a whole and a foreign status alone are not green (`test_opening.py`).
- [x] 5. A change the original closed is not opened under another branch name, nor inside a branch that holds one of its commits (`test_sent_branch.py`).
- [x] 6. A news branch the fork's main has moved past is dropped and made anew, green or not, and a refused step names the reason and not the first line of git (`test_news.py`).
- [x] 7. The pull request comes from `upstream-send/<name>`. A push of walle at the opening or later never shows in it before the program has judged it, and the branch is deleted in the end (`test_sent_branch.py`, `test_finish.py`).
- [x] 8. A pointer of Git LFS and a file that is no valid UTF-8 are reported and hold the change back (`test_private.py`).
- [x] 9. The 24 hours without a fault are asked again right before each opening, with one reading of the clock. A fault noted during the run counts, a deploy that ends during the run changes nothing (`test_at_home.py`).
- [x] 10. An empty, cut off or zeroed record gives one sentence that names the file. A damaged line of the deploys is told and counts as a fault of every role (`test_at_home.py`).
- [x] 11. A word added to the list later is searched in every pull request that is already open (`test_private.py`).
- [x] 12. A deploy notes its start and its end, one that never ended counts as a fault, and the order of the lines counts when the clock stood back (`test_at_home.py`).
- [x] 13. Title and text name only what is new, not what an older merged change was about (`test_sent_branch.py`).
- [x] 14. The name of an account in other capitals is the same account (`test_sent_branch.py`).
- [x] 15. Each of these turns a test red when it is taken out: the last look at the branch before the opening, the task about a moved branch, the lease when a branch is deleted, the search by shape in texts, and the same search for file names in older commits (`test_sent_branch.py`, `test_private.py`).

## Left out

- Solving a conflict. That needs judgement, so it is a task for walle.
- Sending a change nobody runs at home.
- Finding private values that are neither on walle's list nor have the form of a home address, a network card number or a common key. A mail address is found only when it is on the list, never by its form.
- Secrets in a fork. News of the original runs there like any commit, so a fork holds none.
