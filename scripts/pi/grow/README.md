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
| [places.toml](../../../inner/skills/care/walle-skill-grow/places.toml) | address, repositories and the names of the two branches, once for both sides |
| `walle_guard/guard.py` | one look of the watcher: build, tell, ask again, hand over |
| `walle_guard/plan.py` | what he should have now, and which older version stays |
| `walle_guard/trial.py` | what is on trial: finish it, book it, go back |
| `walle_guard/box.py` | every command into the box |
| `walle_guard/control.py`, `words.py` | on and off, the messages and the status |

## The live state

The live state is the owner's `main`, and on it one commit for each open pull request of the fork that passes, in the order of their numbers. Author, date and message are fixed: the date is the one of the owner's newest commit. git reads no settings of the machine. So the box and the Pi get the same commit id, and neither has to believe the other.

Whole files join, never lines. When a file is no longer what the pull request started from, the pull request waits. How git joins lines depends on its version and settings, and the result is a file that no check has seen.

## Rules that keep it safe

- **The check lies outside the box.** walle is root in his box. The Pi reads from the box only whether he is quiet, healthy and has the checked files, and believes none of it when it decides what goes live.
- **The rules come from the owner's `main` alone.** A pull request that changes `rules.toml` is judged by the old rules, and the file belongs to a protected skill.
- **An accepted test stays as it is.** Whether a changed test is a weaker one, no program can say for sure: it can be emptied, renamed or switched off in many ways, and Python's parser differs between the box and the Pi. So each change of one waits for the owner. New tests go live in a new folder, and `scripts/check/run_tests.py` runs each folder in a process of its own and turns red when one changes a file of the checkout, whatever its name is. Each process gets an empty place for compiled files, so none finds what another one left there. That stops mistakes; against code that wants to cheat a green check proves nothing.
- **A green run counts only for its own pull request.** The watcher asks for the runs of the owner's repository for exactly the branch and the newest commit of the pull request, from walle's fork, and takes the newest run of each workflow file. The check run of a foreign app is not among them, whatever its name, and neither is a run for the same commit from another branch or from somebody else's fork. Both workflows start only for pull requests to `main`. When the same commit also goes to another branch of the owner, the pull request waits. GitHub starts no run for a pull request that conflicts with `main`, so one that GitHub does not call mergeable waits, too. That is asked when it is green or has no run at all, and again whenever `main` moved.
- **Nothing of the fork runs on the Pi.** It reads commits and files with git and starts none of them. What git or the box answers is read up to a limit, and the archive with his rules and skills also up to 2300 entries, ten times what he has, and for at most 30 seconds; git itself has a limit of memory and of disk, and so has the unit. Each pull request is fetched by itself, so one that is too large, or that takes too much memory to unpack, holds back only itself, and it is not asked for again. What waits keeps no list of files in the memory. All of them together may take one gigabyte. Above that no more comes, `make grow-status` says why, and `make grow-off` followed by `make grow-on` empties the store. Closed ones count, too: without them nobody can say what the owner refused, so a look that cannot have one of them ends, and only what the owner closed or undid still leaves. The job in the box fetches a branch only when it never had a pull request, each one by itself, and its own store begins anew when it is full, at most once a day. No key lies there; it reads GitHub as anybody can.
- **The owner's no needs nobody else.** A state that brings nothing new, because the owner merged or closed something, is taken without `inner-live`, and nothing walle changes on GitHub in the same minute holds it up. Else a box whose key has ended could keep what the owner closed. The list of all pull requests is the first question of a look. When a later one gets no answer, or nobody can read the rules, the list alone is enough to let go what was closed. Then he stays with the main he was last well with. A newer one comes only when something he has is gone there, or is again as it was before, because the owner took it back. When GitHub names a newer `main` and does not send it, that holds back neither of the two. What leaves goes first and alone, so something the owner undid on their `main` can come one switch later. A question to the box that fails, is cut off or gets a senseless answer counts as "busy". When he looks busy for three hours, the watcher takes the next state all the same, because Hermes can keep the mark of an answer that is over.
- **Facts are asked twice.** Right before a switch the watcher asks for the open pull requests, the owner's `main`, `inner-live` and the runs of everything new again. When one of them moved, or the newest run is another one or not green, the next look decides. A switch that was cut off is finished only when GitHub still says the same. When it says something else, or nothing, the way back comes first.
- **What made him ill stays out alone.** The watcher first builds the state that everybody can work out and compares it with `inner-live`. Then it builds the same once more from the same facts, without the pull requests that made him ill, and hands that over. When only one thing was new, that one is to blame. When several were, `single` in the memory names them, and the first half of them comes next, the lowest numbers first. When he falls ill again, that half is halved; when he does not, the other one is. So the one at fault among ten shows after four more switches at most, and the rest comes at once then. When several are broken, that begins anew for each. One that is there while he is well is never in doubt again. A new `main` of the owner that changes something below `inner/` comes before them, first with what he had, then alone, because what he had may need something that is gone there. One that changes nothing there takes no turn and no blame, and after a `main` that made him ill it is still the same one for him. What he had comes back together after it, and in halves only when he falls ill again. When a `main` alone makes him ill, he keeps the last good one, his changes stay, and it is tried again once a day. One that makes him ill alone while others still wait may need one of them. `once` in the memory names it, and when something else came, it moves to `later` and gets one more try, but only when nothing else is new, so it never holds up the line. When something makes him ill alone and nothing new waits for its turn or its checks any more, it stays out until it changes, and so does everything in `once`, because nothing came that could help.
- **Blame needs a proof.** An illness counts against a change only when he is well again without it. When he is ill with the last good version, too, the message blames nothing, and the change gets another try once he is well.
- **A newer version does not take away the good one.** While GitHub checks new commits of a pull request that is live, or cannot merge them, he keeps the version he has, for 24 hours at most. The same holds when GitHub runs the checks of a live one once more, or does not know yet whether it fits a `main` that moved a moment ago. That day goes on as long as anything of the pull request waits, so a draft or another commit in between does not begin it anew. When the owner refused the same files elsewhere, the no comes first.
- **A no is known by its files.** A change that holds everything a closed one brought waits. So does a new skill of the same folder name, wherever it lies, and a change of a file the closed one touched, until that file changed on the owner's `main` after the no. One with a lower number may go on when walle already had this commit. Only the watcher knows that, so `inner-live` can hold one that he does not get. A merge counts as a no once all files it brought are gone, or, when it brought none, once every file of it is again what it was before. The Pi remembers each commit he had, so an older version of a closed one stays out, too; `make grow-off` and `make grow-on` end that memory for commits nobody shows any more. The same text under a new name is not recognised: no program can say that two texts mean the same.
- **A missing fact is no answer.** A closed pull request that GitHub shows but does not send, or a git that was killed or ran out of time or memory, ends the look. After three looks that ended at the same commit, that commit counts as unreadable for as long as it goes on, so one pull request cannot stop all the others. A closed one that nobody can read is named to the owner. Only a clear no of git, or too much output, speaks against a pull request at once.
- **No answer means nothing new.** Without internet, or with "too many requests", the watcher takes a note, and a switch that was cut off goes back.
- **Written first, then done.** What is on trial goes into `state.json` before the box takes it. A look that was cut off is finished by the next one, and the status says that it was. One that only took something away goes on also when GitHub says something else by then, as long as that gives him the same rules and skills.
- **The way back needs no healthy Hermes.** The commit goes into the box through a second container with the same files, `docker run --volumes-from`, without a network. That works while Hermes lies on the ground. It needs no room on the Pi either: from the restart on, a note that its disk does not take stops neither the way back nor `make grow-off`. The owner reads then that the note is missing, and with that disk no later look begins anything. `make grow-off` brings its script to the memory of the Pi (`/dev/shm`), as every script of `scripts/pi/run.sh`, so a full disk does not keep it from starting.
- **The name guard is not bypassed.** The job pushes without the hook of `walle-name-protect`, because it only sends commits that are public already: the owner's `main` and the heads of pull requests. What walle writes himself he pushes by hand, through the hook.

## How the loader is held at one commit

The loader of Hermes in Infinito.Nexus fetches a repository and a branch at every start. It takes no commit id: with one, a first clone fails and Hermes does not start.

So the watcher puts a bare repository `held.git` into the loader's own clone, `/opt/data/charter/.git/`, pushes the checked commit there as `main`, and sets `url.<held.git>.insteadOf` in the settings of that one clone. The loader asks for the owner's repository as always and gets the checked commit, also without internet. A fresh box has no clone and no such line, so it starts from the owner's `main`, and the watcher brings the live state at its next look.

A power cut can tear `held.git`. Each hand-over checks it first and makes it anew when it is broken. It also removes the locks a killed git left in it and in the clone. Before that it notes which there are, and then asks the box whether a git still works in that folder: the loader or a deploy can, and its lock is no leftover. It waits a minute for it. A git that hangs in his container ends with one more restart; one that works outside of it does not. After ten minutes such a one counts as hanging, and nobody waits for it any more, so it can hold up the owner's no for one look.

`WALLE_INNER_SOURCE` must be `upstream`. With `fork`, a fresh box would start with `inner-live`, which walle can write. `make grow-on` refuses that.

While growing is on, a deploy or a restart starts Hermes with the held commit, not with the newest `main`. A new `main` arrives with the next switch.

The box and the Pi must build with the same `walle_grow`. When the owner merges a new version of it, `make grow-status` asks for `make grow-on`. That brings the new program to the Pi and the owner's `main` to the box at once, so both have it. What was live comes back with the next look, without a second message.

## The watcher of the containers

`walle-watch` restarts ill containers, unless a deploy runs. The watcher of the growth puts up the same sign, the unit `walle-deploy` in the box, while Hermes restarts. Its description says who put it up, so it never takes down the sign of a real deploy. When a deploy comes in between, the trial counts as not made and is finished after it.

## Questions to GitHub

Without an account GitHub answers 60 questions an hour for each internet address. One look asks one question for each hundred pull requests there ever were, two more for each open one that keeps the rules and was not green yet, for its runs and for whether it can be merged, and before a switch the list and the runs of everything new again. A green answer is remembered for six hours, so one that is live costs two questions in that time and one whenever `main` moved, and a check that ran again and is red is still noticed: the box asks each time, and when `inner-live` begins to differ, the watcher forgets what was green and asks for each open one once more. Measured with 6 open ones: the look that brings all of them asks 20 questions, each later one asks 1, and 2 while one of the six is checked again. That is about 5 questions an hour instead of 21.

`tell`, `walle-pr-watch` and `walle-issue-watch` ask from the same address, too; `walle-pr-watch` alone asks one question an hour for each open pull request, and five when something new was written there. Together about 35 open ones that are live fit into an hour, or about 12 whose checks are running or red. In an hour in which `inner-live` begins to differ, as it does whenever something new turned green, each open one costs two more, so then about 15 fit. With more, a look sometimes gets no answer. What it found green until then stays known, so the next one gets further. git itself does not count.

## State on the Pi

| Place | Holds |
| --- | --- |
| `/usr/local/lib/walle-grow` | the program with `settings.toml` and `places.toml`. `make grow-status` says when one of them differs from the owner's `main`; `make grow-on` renews it |
| `/etc/walle-grow` | the names of the box |
| `/var/lib/walle-grow/state.json` | what is live, the last good commit, what failed, what was told |
| `/var/lib/walle-grow/owner.git` | the commits; `refs/walle/good` keeps the last good one from being cleaned away |

`journalctl -u walle-grow` shows when it ran and the exact words of an error. `make grow-status` shows what it found.

## Tests

```bash
python3 -m unittest discover -s tests/pi/grow -t .
bash tests/pi/grow/journey/run.sh tests/pi/grow/guard/loader_stub.sh
```

The first line keeps and breaks every rule, with real git repositories on disk, a stand-in for GitHub and one for Incus. It is part of `make test`. The rules file of these tests is their own; `promises/test_one_place.py` reads the real one. The second one needs Docker and about two minutes, and runs on GitHub when a part of growing changes: two containers without internet play the Pi and the box. Give it `roles/web-app-hermes/files/shell/charter-sync.sh` of Infinito.Nexus instead, and the box starts with the real loader. `loader_stub.sh` is a stand-in of our own for what that loader does; nothing was copied, because its licence differs. The steps on a real Pi stand in [grow.md](../../../tests/on-pi/grow.md).
