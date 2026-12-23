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
| Hermes sessions, older than 90 days | | yes, in the first week of a month, the sessions stay too | |
| Docker images and build cache | | | yes, from 5 GB and 2 GB on |
| Clones under `/srv/hermes-local` | | | yes, a clean one that rested for 14 days as a proposal |
| Disk | | | yes, from 80 percent on |

Apart from the logs and the folder `archive` for the sessions, it never touches Docker volumes, `state.db`, the vault, memories, skills or `SOUL.md`.

## What keeps an entry in the temp directory

When in doubt the entry stays, and the report says why. If something in an entry cannot be deleted, the report says that it is only partly deleted. An entry stays while one of these is true:

- **It is young.** Something in it was changed, moved or unpacked in the last 3 days. A date in the future counts as young.
- **The clock jumped.** A Pi without power can wake up in the wrong year. After a jump, or after more than 3 days without power, nothing is deleted for 3 days.
- **It is in use.** A process has something in it open, runs from it or works in it. A process that cannot be looked at counts as well.
- **It is special.** It holds a mounted folder, a container sees it, it holds a socket, or it holds files of another user.
- **It holds open work.** Every git clone in it is checked, however deep it lies. See the next list.
- **It changed** between the check and the deletion.
- **It cannot be read.**
- **Its name** starts with a dot, `walle-cleanup` or `hermes-snap`.

A clone holds open work when one of these is true:

- Files are changed, new, or ignored by git, such as a database beside the code. Only the ignored folders `node_modules`, `.venv` and `__pycache__` do not count, because every build makes them again.
- A commit is on no remote. It does not matter whether it is on a branch, under a tag, on no branch or only in the log of git. So a clone with an amended commit stays.
- It has a stash, or a rebase or merge that is not finished.
- It has no remote, or a remote in a folder that is gone.
- It has no working tree, or a worktree in another place needs it. After you removed such a worktree by hand, `git worktree prune` frees the clone.
- Git cannot read it, or warns while it does.

A link is deleted, never the folder it points to.

## Packing

A pack gets its name only when it is whole and can be read back. Until then it ends in `.partial`. The log goes only after that. A pack that is already there is never replaced: the new one gets the date of the log into its name. A log that a process has open stays.

## The report

Every run ends with `ACTION_NEEDED=yes` or `no`. The scheduled Hermes job uses that line to stay silent when nothing needs a human. The file `last-run.txt` holds time, mode, number of deleted entries, `ACTION_NEEDED` and exit code.

When a step fails, the other steps still run. The report then has a line with `FAILED`, the last line says `yes`, and the exit code is 1, also in `last-run.txt`. While a run works, or when it was killed, `last-run.txt` says `ACTION_NEEDED=unknown rc=1`. When it cannot be written, it is removed.

Only one run works at a time. A second one does nothing, says so and ends with exit code 1. It leaves `last-run.txt` to the first.

## Files on the Pi

These files belong together into one folder: `cleanup.py`, `clock.py`, `clones.py`, `entries.py` and `packs.py`. When you update one, update all.

The script writes these files next to itself: `last-run.txt`, `clock.json` (what it knows about the clock) and `.cleanup.lock`. Python adds `__pycache__`.

The script holds no secret and runs as root through `sudo`, so keep the folder and every file in it owned by root and not writable by the agent.

## Tests

`python -m unittest discover -s tests -t .` runs them all. The ones in `tests/agent` start the real program with real files, clones and processes in a folder of their own. A few need root or the right to mount and are skipped without it.
