# walle-upstream-send

For developers: how the program that sends walle's changes back is built. What it has to do stands in [requirement 015](../../../../../docs/requirements/roles/015-upstream.md).

It needs Python 3.11, git 2.38 and `gh` with a login, nothing else.

It lies inside `walle-skill-grow`, because both carry walle's changes out of his box, and because only the owner changes what lies there.

## One run

```mermaid
flowchart TD
    lock["lock"] --> named["forks from the inventory,<br>forks.yml and the journal"]
    named --> visit["per fork: fetch"]
    visit --> news["news of the original"]
    news --> look["each branch: open, closed,<br>merged or new"]
    look --> finish["merged and released:<br>inventory, then both branches"]
    finish --> send["after the last fork, per opening:<br>clock, last look, second reader,<br>what is quick once more, text,<br>upstream-send branch, pull request"]
    send --> tell["message, state line, journal"]
```

| File | Holds |
| --- | --- |
| `rules.py` | every limit and every yes or no, without GitHub, git or a clock |
| `steps/` | the order of the work; `turn.py` is one run, `fork.py` one fork, `gates.py` what a change passes before it is sent |
| `outside/` | the only places that call `gh`, `git`, the guard of `walle-name-protect` and the second reader |
| `inventory.py` | reads `applications.<role>.source` line by line and changes two values |
| `record.py` | lock, journal, the list of deploys and faults |
| `words.py`, `report.py` | text of a pull request, message for the owner |

## What makes a second run harmless

- GitHub is the memory. Before anything is opened, moved or deleted, the program asks what is there already. The journal only knows which lines were told, which forks it has seen, which released commits are done and when the last pull requests were opened.
- What the original closed is asked for in every run, with the commits GitHub keeps below `refs/pull/`. So it stays closed under another name, as a part of another branch, as a copy or as one new commit, even when journal and branches are gone.
- The inventory changes before the branch goes. A fork the inventory left stays in the journal, so a run that was killed between the two steps is finished later.
- A line of the report is saved before its deed, taken back when the deed fails, and leaves the journal after it was printed. A power cut can repeat a line, never lose one.
- `Limited` and `CutOff` end the whole run. `Refused` ends one fork, or one pull request, and becomes a task.
- A branch is only deleted while it still stands at the commit that was asked about (`--force-with-lease`). Only `upstream-send/<name>` is ever replaced, and only while it stands where the last look saw it. Nothing else forces a push.
- A pull request whose branch somebody deleted is remembered by its number, so the inventory still goes back.

## What the original sees

- The pull request comes from `upstream-send/<name>`, not from walle's branch `<name>`. Only the program moves it, and only to a commit that passed every step of `gates.py`. A push of walle in the wrong moment stays on his branch. When somebody else moves `upstream-send/<name>`, that is a task, and the next commit that passes takes its place.
- Right before a commit goes to `upstream-send/`, `judged` in `changes.py` asks everything once more: the last look at the branch, its day at home, every step of `gates.py`, and the text. The second reader is the last of these steps and can take many minutes, so what is quick is asked again after him: private values, workflows, checks, the branch, faults at home and the switch `stop`. A word that came to the list during the run and a check that turned red meanwhile still count.
- `GitHub.send` is the only way to a POST or a PATCH, and it asks the guard about every finished text first.
- A step in `gates.py` gets the fork, the branch and the commit. It gives nothing, or a reason to wait and the words for the message.
- The last step is [the second reader](../../../../reader/README.md), a program of its own at `/opt/data/charter/inner/reader`: the copy the owner has merged, not one of walle's. `outside/reader.py` takes only one complete object with the word `go`, no finding marked `stop` and a sentence as a yes; an exit code, a late answer or anything else makes the change wait. His sentence goes into the pull request, and without it `judged` gives no text at all. A dry run asks nobody. All questions of one run share 40 minutes, because Hermes ends the whole program after an hour. What is left waits for the next day and is asked first then. After him the program looks at the original once more: when it took something out of its history meanwhile, nothing goes out in this run.

## Which clock counts

- The one of GitHub, from the `Date` of its answers. It is read once for each question, and again right before each opening. A wrong clock at home opens nothing early and no sixth pull request.
- The list of deploys is written by the clock at home. The order of its lines counts: a line that is older than one before it, or lies in the future, happened at the latest when the next fitting line was written. When there is none yet, the run adds a line `seen` with the time of GitHub.
- A run looks at the list once at its start. After that only faults count, so a deploy that ends meanwhile changes nothing in it.

## What is green

GitHub Actions ran on exactly this commit, and every run of a workflow ended with `success`. A workflow that failed at its start has no check: only `actions/runs` shows it, with `startup_failure`. A skipped job inside a green run is fine, a run that was skipped as a whole is not. A red or running check of another app holds a change back, a green one alone never counts.

## What it trusts

- The original. Its news runs in the fork like any commit there, with the rights the workflows of that fork have. So keep no secret in a fork.
- Not what the second reader writes: it is the text of a model that read strange files. It stands in the message like a title from GitHub.
- Not the text that comes from GitHub: titles, branches and errors lose every sign that could make a link in the chat or end their quotation marks, and the words that make a line a task for walle, and a release name has to be a plain word before it reaches the inventory.
- The two halves of news. Everybody can read the original and the fork already, so `push` in `clone.py` sends news past the guard of `walle-name-protect`: that one compares with the fork alone and would hold the news back for a word the original has published. It only lets through one commit that is on no branch yet, the one that joins both halves.
- Its own search for private values is the second line. The first one is the guard that stops walle's push into the public fork. It knows the words on his list, addresses of a home network (IPv4, and IPv6 that begins with `fe80`, `fc` or `fd`), numbers of network cards and the common forms of keys. Only a real network size at the end of the word lets an address pass, as in `192.168.7.0/24`, because roles name their networks like that. It reads each text also as a browser or a program would, twice in a row, so `%22`, `&#49;` and `\u0022` in front of a value do not hide it (`readings.py` of the guard does that for both). It does not know mail addresses, IPv6, a card number without separators or serial numbers that are not on the list.
- What was clean is bound to the list and the search of that day. After a change of either, every open pull request is searched again, with its title and its text.

## The folder at home

| File | Written by |
| --- | --- |
| `settings.toml`, `forks.yml` | walle; `forks.yml` also by the program when it puts a pin back |
| `deploys.jsonl` | `deploy`: the start and the end of a deploy, with role, repository, commit, time and whether it was green. `fault`: role and time. A run: `seen`, only behind a line whose time nobody can trust. |
| `journal.json`, `state.json`, `lock`, `clones/` | the program. Without the journal it repeats lines it told before and forgets forks the inventory left. A dry run writes into `clones/` as well, and nowhere else. |
| `stop` | `off`; while it exists nothing happens |

Only the account of walle can read what the program writes. Nothing is deleted by itself: when a fork is gone for good, delete its folder in `clones/`.

Nothing else noted a deploy inside the box: core writes the commit into the marker of a role and overwrites it with the next one, and the logs of `make deploy` stay on the machine outside.

A record that is empty, cut off or filled with zeros ends the run with one sentence that names the file. A damaged line of `deploys.jsonl` does not end it: the line is told and counts as a fault of every role.

## Tests

```sh
python3 -m unittest discover -s tests/skills/care/upstream -t .
```

They run on invented repositories on disk. `stubs/_stand_in.py` plays `gh` with a clock of its own, keeps its state in a file and refuses every call the program does not need; git reaches the repositories through `insteadOf`, so the program itself knows nothing of a test. `meanwhile` of `bench.py` lets something happen right before a chosen call, such as a push or a fault in the middle of a run. The journey through everything is `test_whole_way.py`.
