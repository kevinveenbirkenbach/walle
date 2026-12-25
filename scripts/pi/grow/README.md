# Growing

The owner's page is [guide/growing.md](../../../docs/guide/growing.md), the requirement is [017](../../../docs/requirements/system/017-walle-grows.md). This page explains how it is built and why.

## Parts

| Where | What | Runs |
| --- | --- | --- |
| walle's box | job `skill-grow` in the timetable of Hermes: opens pull requests, keeps `main` of the fork at the owner's `main`, shows the live state on `inner-live` | minutes 5, 25 and 45 |
| Pi, outside the box | `walle-grow.timer`: builds the same state itself, compares, switches, goes back, tells | minutes 15, 35 and 55 |
| Owner's computer | `make grow-on`, `make grow-off`, `make grow-status` | when he asks |

Both programs share the package `inner/skills/care/walle-skill-grow/walle_grow`. The watcher `scripts/pi/grow/walle_guard` stands on it. Both use Python's standard library and git, nothing else, and call no model.

| File | Holds |
| --- | --- |
| `walle_grow/state.py` | the live state as a function of public facts |
| `walle_grow/look.py`, `judge.py`, `pages.py`, `proofs.py`, `rules.py` | what passes and why something waits |
| `walle_grow/box.py` | what the job in the box writes to GitHub |
| `walle_guard/guard.py` | one look of the watcher: finish, build, tell, switch, go back |
| `walle_guard/box.py` | every command into the box |
| `walle_guard/control.py`, `words.py` | on and off, the messages and the status |

## The live state

The live state is the owner's `main`, and on it one commit for each open pull request of the fork that passes, in the order of their numbers. Author, date and message are fixed: the date is the one of the owner's newest commit. git reads no settings of the machine. So the box and the Pi get the same commit id, and neither has to believe the other.

Whole files join, never lines. When a file is no longer what the pull request started from, the pull request waits. How git joins lines depends on its version and settings, and the result is a file that no check has seen.

## Rules that keep it safe

- **The check lies outside the box.** walle is root in his box. The Pi reads from the box only whether he is quiet, healthy and has the checked files, and believes none of it when it decides what goes live.
- **The rules come from the owner's `main` alone.** A pull request that changes `rules.toml` is judged by the old rules, and the file belongs to a protected skill.
- **An accepted test stays as it is.** Whether a changed test is a weaker one, no program can say for sure: it can be emptied, renamed or switched off in many ways, and Python's parser differs between the box and the Pi. So each change of one waits for the owner. New tests go live in a new folder, and `scripts/check/run_tests.py` runs each folder in a process of its own and turns red when one changes a file of the checkout. That stops mistakes; against code that wants to cheat a green check proves nothing.
- **Only the owner's workflows count.** The watcher asks for the runs of the owner's repository for exactly the newest commit, and takes the newest run of each workflow file. The check run of a foreign app is not among them, whatever its name. When the same commit also goes to another branch, the runs of both look alike, so the pull request waits.
- **Nothing of the fork runs on the Pi.** It reads commits and files with git and starts none of them. What git or the box answers is read up to a limit, git itself has a limit of memory and of disk, and so has the unit. Each pull request is fetched by itself, so one that is too large, or that takes too much memory to unpack, holds back only itself, and it is not asked for again. What waits keeps no list of files in the memory. All of them together may take one gigabyte. Above that no more comes, the owner hears why, and `make grow-off` followed by `make grow-on` empties the store. Closed ones, which only serve for comparing, get half of it. The job in the box fetches a branch only when it never had a pull request, each one by itself, and its own store begins anew when it is full, at most once a day. No key lies there; it reads GitHub as anybody can.
- **The owner's no needs nobody else.** A state that brings nothing new, because the owner merged or closed something, is taken without `inner-live`. Else a box whose key has ended could keep what the owner closed. When he looks busy for three hours, the watcher takes the next state all the same, because Hermes can keep the mark of an answer that is over.
- **Facts are asked twice.** Right before a switch the watcher asks for the open pull requests, the owner's `main` and `inner-live` again. When one of them moved, the next look decides.
- **What made him ill stays out alone.** The watcher first builds the state that everybody can work out and compares it with `inner-live`. Then it builds the same once more from the same facts, without the pull requests that were new when he fell ill, and hands that over. So one broken pull request holds back neither the others nor what the owner closes. When the owner's `main` alone made walle ill, nothing can be left out, and he keeps the version before it.
- **No answer means no change.** Without internet, or with "too many requests", the watcher takes a note and leaves everything as it is.
- **Written first, then done.** What is on trial goes into `state.json` before the box takes it. A look that was cut off is finished by the next one.
- **The way back needs no healthy Hermes.** The commit goes into the box through a second container with the same files, `docker run --volumes-from`, without a network. That works while Hermes lies on the ground.
- **The name guard is not bypassed.** The job pushes without the hook of `walle-name-protect`, because it only sends commits that are public already: the owner's `main` and the heads of pull requests. What walle writes himself he pushes by hand, through the hook.

## How the loader is held at one commit

The loader of Hermes in Infinito.Nexus fetches a repository and a branch at every start. It takes no commit id: with one, a first clone fails and Hermes does not start.

So the watcher puts a bare repository `held.git` into the loader's own clone, `/opt/data/charter/.git/`, pushes the checked commit there as `main`, and sets `url.<held.git>.insteadOf` in the settings of that one clone. The loader asks for the owner's repository as always and gets the checked commit, also without internet. A fresh box has no clone and no such line, so it starts from the owner's `main`, and the watcher brings the live state at its next look.

A power cut can tear `held.git`. Each hand-over checks it first and makes it anew when it is broken.

`WALLE_INNER_SOURCE` must be `upstream`. With `fork`, a fresh box would start with `inner-live`, which walle can write. `make grow-on` refuses that.

While growing is on, a deploy or a restart starts Hermes with the held commit, not with the newest `main`. A new `main` arrives with the next switch.

The box and the Pi must build with the same `walle_grow`. When the owner merges a new version of it, `make grow-status` asks for `make grow-on`. That brings the new program to the Pi and the owner's `main` to the box at once, so both have it. What was live comes back with the next look, without a second message.

## The watcher of the containers

`walle-watch` restarts ill containers, unless a deploy runs. The watcher of the growth puts up the same sign, the unit `walle-deploy` in the box, while Hermes restarts. Its description says who put it up, so it never takes down the sign of a real deploy. When a deploy comes in between, the trial counts as not made and is finished after it.

## Questions to GitHub

Without an account GitHub answers 60 questions an hour for each internet address. One look asks one question for each hundred pull requests there ever were, one more for each open one that keeps the rules, and one before a switch. `tell`, `walle-pr-watch` and `walle-issue-watch` ask from the same address, too. With one page of pull requests and those watchers, about 6 open ones that keep the rules fit into an hour; with more, a look sometimes gets no answer and the next one goes on. From about 55 on no look comes through any more, until some are closed. git itself does not count.

## State on the Pi

| Place | Holds |
| --- | --- |
| `/usr/local/lib/walle-grow` | the program. `make grow-status` says when it differs from the owner's `main`; `make grow-on` renews it |
| `/etc/walle-grow` | settings and the names of the box |
| `/var/lib/walle-grow/state.json` | what is live, the last good commit, what failed, what was told |
| `/var/lib/walle-grow/owner.git` | the commits; `refs/walle/good` keeps the last good one from being cleaned away |

`journalctl -u walle-grow` shows when it ran and the exact words of an error. `make grow-status` shows what it found.

## Tests

```bash
python3 -m unittest discover -s tests/pi/grow -t .
bash tests/pi/grow/journey/run.sh tests/pi/grow/guard/loader_stub.sh
```

The first line keeps and breaks every rule, with real git repositories on disk, a stand-in for GitHub and one for Incus. It is part of `make test`. The second one needs Docker and about two minutes: two containers without internet play the Pi and the box. Give it `roles/web-app-hermes/files/shell/charter-sync.sh` of Infinito.Nexus instead, and the box starts with the real loader. `loader_stub.sh` is a stand-in of our own for what that loader does; nothing was copied, because its licence differs. The steps on a real Pi stand in [grow.md](../../../tests/on-pi/grow.md).
