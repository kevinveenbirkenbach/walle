# Backup on the real Pi

Ten steps, about 90 minutes, most of it waiting. Steps 1 to 4 and 6 to 10 run on the owner's computer in the folder `walle`. Step 5 runs in walle's box. Before you start, do steps 1 to 4 of [Copies of walle](../../docs/household/backup.md), so that `config.env`, the key and the account for the messages are there.

Every `OK` and `FAIL` below must come out, sometimes after a time stamp or more lines. Note the time of each step: the page [The Pi is broken](../../docs/household/pi-is-broken.md) still holds estimates.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `make backup-install` | `OK: the copies start tonight at 22:00` |
| 2 | `make backup-second ADMIN=<your login>@<server>`, only with a second place | `OK: the second place is ready` |
| 3 | `make backup-now` | `OK: the copy is made, read back and marked good` |
| 4 | `make backup-now & sleep 5; make backup-now; wait` | One `FAIL` that names another run, and one `OK` |
| 5 | In the box, as root, with the folder from `BACKUP_DIR`: `ls /srv/homedisk/backup; incus list` | Two errors: walle finds neither the copies nor Incus |
| 6 | `make backup-test` | A table with `ok` in all five lines, then `OK: the copy of ... came to life`. walle answers in his chat meanwhile, once and not twice. |
| 7 | Tell walle in his chat: "Remember that the test word is plumtree." Then `make backup-restore DATE=<today>` and type the date again | The plan, the table with five times `ok`, then `OK: ... is back as he was at ...` |
| 8 | Ask walle in a new chat: "What is the test word?" | He does not know it |
| 9 | `make backup-news`, only with a messenger | `OK: the test message was taken`, and the message arrives from the account of step 3 of the guide, not from walle |
| 10 | `make status` | The newest good copy is 0 to 2 hours old, in both places when you have two, and no line starts with `PROBLEM` |

Something else came out? Keep the whole output and write it into the pull request without names, addresses and keys.
