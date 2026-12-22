# The Pi is broken

You have a new Pi and an empty disk, and you want walle back with everything he remembered. These twelve steps bring him back. Plan an afternoon: about four hours, most of it waiting. The times are estimates until walle has measured them on his own Pi.

You need:

- a new Pi with an empty SSD of at least 256 GB, as in [Build your own walle](setup.md),
- a data disk: the old one with its copies, or a new one and the server that holds the second copies,
- your own computer with the folder `walle`, its `config.env` and its `inventory/live`,
- from your password manager: the disk passphrase, the sudo password and the vault password,
- the paper with the key of the copies.

Every command runs on your own computer, in the folder `walle`. `OK: ...` means the step worked. `FAIL: ...` names the reason: fix it and run the same command again. Do steps 7 to 11 on the same day. At 22:00 the new, still empty walle gets a copy too, and you do not want to mix it up with the real one.

| # | Do this | Time |
| --- | --- | --- |
| 1 | Write the system onto the empty SSD: connect it to your computer and do [step 2 of the set-up guide](setup.md#2-write-the-encrypted-system-onto-the-ssd), `lim --type guided`. Give the same answers as the first time: the same `PI_HOST`, the same `PI_ADMIN_USER` and the same sudo password. | 45 min |
| 2 | Put the SSD into the new Pi. Plug in the network cable, then the power. In your router, give the new Pi the address in `PI_ADDRESS`. | 10 min |
| 3 | Make your computer forget the old Pi: `ssh-keygen -R <PI_ADDRESS>`. | 1 min |
| 4 | Do [step 3 of the set-up guide](setup.md#3-unlock-the-pi-and-check-its-fingerprint): `make unlock`, compare the three fingerprints, say `yes`. Then `make hostkey-verify` must say `OK`. | 10 min |
| 5 | Run `make deploy`. It builds the Pi and a new, empty walle. | 90 min |
| 6 | Connect the data disk to the Pi and open it as its guide says, so that the folder above `BACKUP_DIR` is there again. | 10 min |
| 7 | Run `make backup-install`. When it says that `BACKUP_KEY` is missing, run `make backup-key`, type the key from your paper, and run it again. | 5 min |
| 8 | Do you have a second place? Let its server know the new Pi: `make backup-second ADMIN=<your login>@<server>`. This also locks out the key of the old Pi. | 5 min |
| 9 | Is the data disk new? Bring the copies back from the server: `make backup-fetch MONTH=newest`. With the old data disk, skip this step. | 30 min |
| 10 | Run `make backup-list`. Pick the newest day **before the Pi broke** that says `good`. | 1 min |
| 11 | Run `make backup-restore DATE=<day>` and type the date again when it asks. | 25 min |
| 12 | Say hello to walle and ask him something he knew before. Then run `make backup-now` and `make status`. | 10 min |

walle is back as he was on that evening. What he learned later is gone. People who took back their consent stay deleted.

No day before the Pi broke in step 10? Then the copies of that month lie in another folder of the server: run `make backup-fetch MONTH=<month>` with the month before, such as `2026-11`.

## Your computer is gone too

Do this before step 1, on another Linux computer:

1. Do [step 1 of the set-up guide](setup.md#1-prepare-your-computer), "Prepare your computer". Do not make new settings files.
2. Copy `config.env` and `inventory/live` from your USB stick into the folder `walle`.
3. Make a new SSH key if you did not save the old one: `ssh-keygen -t ed25519`. `lim` asks for it in step 1.
4. Do you have a second place? Log in to that server once and compare its fingerprint, so that this computer knows it. With a new SSH key, first add it there through the web page or the screen of the server.

## The Pi was stolen

Change every password and token that walle used, because the thief may have them: [Revoking credentials](revoking.md). Step 8 locks the old Pi out of the server. The copies there are safe: the Pi could only add new ones.
