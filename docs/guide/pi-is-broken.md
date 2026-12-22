# The Pi is broken

You have a new Pi and an empty disk, and you want walle back with everything he remembered. These twelve steps bring him back. Plan an afternoon: about four hours, most of it waiting. The times are estimates until walle has measured them on his own Pi.

You need:

- your own computer with the folder `walle`, its `config.env` and its `inventory/live`,
- your vault password, and the paper with the key of the copies,
- a copy: the old data disk, or the server that holds the second copies.

Is your computer gone too? Take `config.env` and `inventory/live` from your USB stick and put them back into the folder `walle` first.

Every command runs on your own computer. `OK: ...` means the step worked. `FAIL: ...` names the reason: fix it and run the same command again.

| # | Do this | Time |
| --- | --- | --- |
| 1 | Write the system onto the new disk: connect it to your computer and run `lim --type guided`. Give the same answers as the first time, with the same `PI_HOST` and `PI_ADMIN_USER`. The set-up guide lists every question. | 45 min |
| 2 | Put the disk into the new Pi. Plug in the network cable, then the power. In your router, give the new Pi the address in `PI_ADDRESS`. | 10 min |
| 3 | Make your computer forget the old Pi: `ssh-keygen -R <PI_ADDRESS>`. | 1 min |
| 4 | Run `make unlock` and type the disk passphrase. Compare the new fingerprint on the screen of the Pi, as in the set-up guide, then run `make hostkey-verify`. | 10 min |
| 5 | Run `make deploy`. It builds the Pi and a new, empty walle. | 90 min |
| 6 | Connect the data disk to the Pi and open it as its guide says, so that the folder above `BACKUP_DIR` is there again. | 10 min |
| 7 | Run `make backup-install`. When it says that `BACKUP_KEY` is missing, run `make backup-key`, type the key from your paper, and run it again. | 5 min |
| 8 | Is the old data disk in the Pi? Then go to step 10. Otherwise let the server know the new Pi: `make backup-second ADMIN=<your login>@<server>`. This also locks out the key of the old Pi. | 5 min |
| 9 | Bring the copies back from the server: `make backup-fetch MONTH=newest`. | 30 min |
| 10 | Run `make backup-list` and pick the newest day that says `good`. | 1 min |
| 11 | Run `make backup-restore DATE=<day>` and type the date again when it asks. | 25 min |
| 12 | Say hello to walle and ask him something he knew before. Then run `make backup-now` and `make status`. | 10 min |

walle is back as he was on that evening. What he learned later is gone. People who took back their consent stay deleted.

Was the old Pi stolen? Then also change every password and token that walle used, because the thief may have them. The copies in the second place are safe: the Pi can only add there.
