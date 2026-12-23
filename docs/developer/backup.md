# Backup

For developers: how the copies of the box are made, kept, tested and brought back. The decisions and the measurements stand in [requirement 010](../requirements/010-backup.md).

## Parts

| Where | What |
| --- | --- |
| `make/backup.mk`, `scripts/backup/*.sh` | the targets on the control host; they talk to the Pi through Ansible |
| `scripts/backup/account.sh` | asks for the token of the account that writes the messages, checks it and puts it into the vault, beside the name of the account. `install.yml` stops when that name is walle's own. |
| `scripts/backup/install.yml` | puts the program, the settings, the keys and the timers on the Pi |
| `scripts/backup/pi/walle_backup/` | the program on the Pi, packed as `/usr/local/lib/walle-backup.pyz` by `build.sh` |
| `scripts/backup/pi/in_box/inside.py` | the checks that run inside the second box |
| `scripts/backup/second/` | what runs on the server: `serve.sh` answers the Pi, `tidy.sh` deletes old months, `setup.sh` installs both |
| `inner/skills/home/forget-person/` | walle's side of a deletion; the same script cleans an old copy |

On the Pi: `/etc/walle-backup` holds the settings and keys, `/var/lib/walle-backup` the state and the list of deletions, `BACKUP_DIR` the restic repository. Everything belongs to root. `systemctl list-timers 'walle-backup*'` shows the timers, `journalctl -u 'walle-backup@*'` what they did.

## One night

1. Take the lock. A second run stops here.
2. Remove what a cut-off run left: old locks, copies that carry `unchecked`, half-written files.
3. Read every file of the repository and compare its bytes with its name, which is its SHA-256. `restic check` finds files that are missing. Damaged files are taken out after a second look, and the copies that lost something are marked `damaged`. A disk error stops the night instead, because the file may be fine at the next try.
4. Check the free space.
5. Freeze the box with a btrfs snapshot and let restic read it. The new copy carries `unchecked`.
6. Drop the snapshot, read the new files back from the disk and check that no piece is missing. Only then `unchecked` becomes `good`.
7. Look at damaged copies again: the new copy may have brought their pieces back. What is still missing is cut out of them, or restic would refuse to clean up from now on. Such a copy also carries `repaired` and never becomes good again.
8. Delete what the numbers no longer keep. Copies that are not good never count, and the newest good copy always stays.
9. Send the good copies of this month to the second place.

A file `.reserve` of 256 MiB lies in the folder of the copies. A failed run deletes it, so that there is room to clean up on a full disk. The next run creates it again.

## The second place

The Pi logs in with a key that is bound to `serve.sh`. The script knows four words: `months`, `room`, `check <month>` and `month <month>`. The last one starts `rclone serve restic --append-only`, so restic on the Pi can add files and read them, and the server refuses to change or delete one. Each month has its own repository. The server creates only the month of its own clock, and `tidy.sh` keeps the newest seven that hold a copy. It counts months and never reads dates that the Pi wrote. When a month is over, `serve.sh` takes away the right to write in it, so nothing can be added to it either. The keys of the running month are closed after its first copy.

The server takes nothing new while less than 5% of its disk are free, and ends a connection that fills it up. Reading goes on. The first copy of a month is sent in full. Later ones send only what changed. The server reads back every file of the month after each copy. Once a month the Pi also runs `restic check` over all months, which finds files the server lost, and after such a find again every night until they are back or the month runs out. A night may send for ten hours at most, the hourly look for three.

## The second box

`make backup-test` and `make backup-restore` build an Incus container `walle-second` in a project of the same name. The project blocks every network card. The container starts only the base system (`systemd.unit=basic.target`, timers masked), then `inside.py` turns off every restart policy, starts Docker and starts the database alone. walle, his messengers and his timers never start. The box gets at most 1 GiB of memory and the disk limit of walle's own box. It is removed at the end, also after an error. What a killed run left is removed by the next one.

The answer must hold all five checks. Their counts are kept: less than half of the last test is a failure, once, because an emptied walle would otherwise push out every full copy in silence.

A restore uses the same box: deletions first, then a snapshot of the clean state, then the checks. Only after that walle is stopped. The Pi reads his list of deletions once more from his disk, without following links, and stops when somebody was added meanwhile. Then it saves his state and an Incus snapshot, empties his root folder and fills it from the second box. Emptying comes first, because his disk limit counts both.

The key `user.walle-backup.restore` on the box marks a restore at work: `halted` until the Incus snapshot `walle-before-restore` is complete, then `replacing`. When a later run finds the key, it starts walle again, and after `replacing` it brings the snapshot back first. The hourly look does that at the latest, and three minutes after a start of the Pi.

## Deletions

`people/<time of consent>/person.json` in walle's data holds the names and contacts of one person. `people/withdrawn.csv` holds two dates per deleted person and nothing else. The time of the consent, to the second, is the key: an old copy still holds a folder of that name, and the record in it says what to look for. The Pi reads the list every hour and before every restore, takes only lines of two dates, and keeps it on the system disk and beside the copies. When it grew, it goes to the second place within the hour. `make backup-fetch` reads the lists of all months there. The list only grows.

`forget.py` deletes the folder, the direct chats, every memory entry, line, message and packed log that names the person, and the stored pictures and sounds. In programs and settings it takes out only contacts and full names, so that a first name that is also a common word breaks nothing. A name counts with an s at its end too, unless somebody else is called that, as Jens is beside Jen. A name or contact that somebody else with a folder has too is left alone, and walle is told to look himself. A file or folder that is named after the person goes as a whole. When one file cannot be searched, the others are done, the script names it and fails, and the folder of the person stays for the next try.

## Limits

- A copy holds the root disk of the box and nothing else. Attached disks, such as the films, are not in it. The restore plan names them.
- A copy that is older than the folder of a person cannot be matched with the list of deletions. That is why every person needs a folder before the first copy.
- The monthly test finds accidents. It is no proof against somebody who took over the box; the older copies are.
- The box must be a container on a btrfs pool. A virtual machine is refused.
- Copies share their unchanged files. One damaged file can damage several copies at once. The next night mends it when the box still holds the file. The second place is the answer to a dying disk.
- An old copy holds a deleted person, encrypted, until it runs out: about six months on the Pi, about seven in the second place.
- Whoever has root on the Pi can read the copies and can send bad new ones. He cannot delete or change the old ones in the second place.
