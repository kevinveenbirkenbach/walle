# Housekeeping of the agent host

For developers: how the nightly cleanup on the agent host works and what it never touches.

`scripts/agent/cleanup.py` tidies up. It only looks, unless you tell it to act:

- Without an argument it is a dry run. It changes nothing but its own files, which are listed below.
- `--apply` acts at once.
- `--auto` acts only while a file `apply.enabled` lies next to the script. A scheduled job stays a dry run until an operator creates that file.

Any other argument ends with an error that names it.

## What happens to what

| What | Deleted | Only packed | Only reported |
| --- | --- | --- | --- |
| Entries of the agent user in `/tmp`, older than 3 days | yes, if nothing below keeps them | | |
| Rotated Hermes logs (`*.log.1`, `*.log.2`), older than 14 days | | yes, the pack takes the place of the log | |
| Hermes sessions, older than 90 days | | yes, all of them on each of the first 7 days of a month, the sessions stay too | |
| Docker images and build cache | | | yes, when more than 5 GB and 2 GB of them can be freed |
| Clones under `/srv/hermes-local` | | | yes, a clean one that rested for 14 days as a proposal |
| Disk | | | yes, when more than 80 percent are used |

In the data of Hermes it changes only the folders `logs` and `archive`. It never touches other Docker volumes, `state.db`, the vault, memories, skills or `SOUL.md`.

Packs and archives are never deleted. Remove old ones by hand.

## What keeps an entry in the temp directory

When in doubt the entry stays. The report has a line for it that starts with `keep` and says why. Such a line never raises `ACTION_NEEDED`, so look at them now and then. An entry stays while one of these is true:

- **It is young.** Something in it was changed, moved or unpacked in the last 3 days. A date in the future counts as young.
- **The clock is in doubt.** A Pi without power can wake up with an old date, and a file from that time looks older than it is. So nothing is deleted for 3 days after a restart, after the clock jumped by more than an hour since the last run, and after the very first run.
- **It is in use.** A process has something in it open, runs from it, works in it, or names it in its command line or its settings. The folder a program was started in does not count there, because every program inherits it from a shell. A process that cannot be looked at counts as well. A name that only starts like the entry counts too, so an open `/tmp/job.log` keeps `/tmp/job`.
- **A container uses it,** also one that is stopped. That includes the place of a volume, the compose files and the file with settings it was started from.
- **Another clone may read from it.** While the list of one clone in `/tmp` or `/srv/hermes-local` cannot be read, no folder is deleted, because nobody knows which one that clone needs. This is a failed step as well.
- **It is special.** It holds a mounted folder, is mounted in another place, holds a socket, or holds files of another user.
- **It holds open work.** Every git clone in it is checked, however deep it lies. See the next list. A repository of another tool, such as Mercurial, always counts as open work.
- **It changed** between the check and the deletion.
- **It cannot be checked.** This is a failed step as well.
- **Its name** starts with a dot, `walle-cleanup` or `hermes-snap`. Such an entry has no line in the report.

A clone holds open work when one of these is true:

- Files are changed, new, or ignored by git, such as a database beside the code. Only the ignored folders `node_modules`, `.venv` and `__pycache__` do not count, because every build makes them again.
- A commit, or a tag with a text of its own, is on no remote. The program asks the remote itself, so a clone stays while its remote does not answer. It does not matter whether the commit is on a branch, under a tag or on no branch at all. So a clone with an amended commit stays.
- It once fetched a branch that is gone from the remote, and it was not merged as it was, or it was merged after the last fetch. Nobody can tell whether those commits are kept somewhere else.
- It has a stash, or a step such as a rebase or a merge that is not finished.
- It has no remote, or one that would go with it.
- Git hides something: large files of git lfs, files that go through a filter, files in a submodule that was never fetched.
- Another clone or a worktree in another place needs it, or its worktree is not where it was. This also happens when the cleanup deleted the worktree itself.
- It has no working tree.
- Git cannot read it, or warns while it does. A clone made with `--filter` always warns.

A link is deleted, never the folder it points to.

To delete an entry, the program first moves it into a folder of its own, `/tmp/.walle-cleanup-*`. There it looks once more, and puts the entry back when something needs it. If a run is cut off at that moment, the next one that acts puts the entry back, and a dry run says that it waits. If the deletion had begun, some of its files are gone; nobody had needed them. When the disk is full, the entry is deleted in its place. If a file cannot be deleted, the rest goes back too, and the report says `only partly deleted`.

## When a clone stays and you do not know why

| The report says | How to look | How to free it |
| --- | --- | --- |
| `dirty=` | `git status --ignored`, `git ls-files -v`. Large files of git lfs count although `git status` is silent | push what you need, or save it and delete the clone by hand |
| `unpushed=` | `git fetch --prune`, then `git log --all --reflog --not --remotes`, then `git fsck --unreachable --no-reflogs` | push, or delete the clone by hand |
| `unpushed=-1` | the text behind the numbers, often a remote that does not answer | repair the way to the remote, or delete the clone by hand |
| `stash=` | `git stash list` | `git stash drop` |
| `remotes=0` | `git remote -v` | push to a remote |
| `its worktree is not where it was` | `git worktree list` | `git worktree prune` |

Any other reason, such as a socket that a program left behind: when you do not need the entry, delete it by hand.

## What it does not see

These can still be lost, so do not keep them only in the temp directory:

- Files that you put into the folder `.git` yourself, such as hooks.
- A stash that was dropped.
- An entry that a command line names only in pieces, such as a name that a shell puts together, or a short name with a space in it.
- A file that only one thread of a program has open, when that thread keeps a list of open files of its own. That is very rare.
- Commits that someone pushed away on the remote. For a while the remote still says that it has them.
- What a clone in some other folder reads from a clone in `/tmp`, as `git clone --shared` makes it. The program looks for such clones only in `/tmp` and `/srv/hermes-local`.
- A tag without a text of its own. Its commit is safe, its name is not.
- Files from a time when the clock was wrong, if somebody set it right again before the next run.

## Packing

A pack gets its name only when it is whole and can be read back. Until then it ends in `.partial`. The log goes only after that. A pack that is already there is never replaced: the new one gets the date of the log into its name. A log that a process has open stays. When a run is cut off just then, the log may be called `*.log.1.packed`; the next run that acts gives it its name back. When another log has that name by then, both stay and the report says `FAILED`: move one of them away by hand.

The programs that list, read and pack the data of Hermes run with the rights of its owner, not as root.

## The report

Every run ends with `ACTION_NEEDED=yes` or `no`. The scheduled Hermes job uses that line to stay silent when nothing needs a human. The file `last-run.txt` holds time, mode, number of deleted entries, `ACTION_NEEDED` and exit code. In a dry run the number says how many would go.

When a step fails, the other steps still run. The report then has a line with `FAILED`, the last line says `yes`, and the exit code is 1, also in `last-run.txt`. Docker that does not answer is a failed step. While a run works, or when it was killed, `last-run.txt` says `ACTION_NEEDED=unknown rc=1`. When it cannot be written, it is removed.

Only one run works at a time. A second one does nothing, says so and ends with exit code 1. It leaves `last-run.txt` to the first. A program that the cleanup starts, such as `git`, is stopped after two hours.

## Files on the Pi

These files belong together into one folder: `cleanup.py`, `clock.py`, `clones.py`, `entries.py`, `mounts.py`, `packs.py` and `reasons.py`. When you update one, update all.

The script writes these files next to itself: `last-run.txt` and `.cleanup.lock`. Python adds `__pycache__`. What it knows about the clock lies in memory, in `/run/walle-cleanup-clock.json`, so a full disk does not matter and a restart forgets it.

The script holds no secret and runs as root through `sudo`, so keep the folder and every file in it owned by root and not writable by the agent.

## Tests

`python -m unittest discover -s tests -t .` runs them all. The ones in `tests/agent` start the real program with real files, clones and processes in a folder of their own. Small programs in `tests/agent/stand_ins` take the place of `sudo`, `runuser`, `setpriv` and `docker`, so nothing of the machine is touched. A few need root or the right to mount and are skipped without it.
