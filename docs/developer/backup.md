# Backup

For developers: how the copies of the box are made, kept, tested and brought back. The decisions and the measurements stand in [requirement 010](../requirements/system/010-backup.md).

## Parts

| Where | What |
| --- | --- |
| `make/backup.mk`, `scripts/household/backup/*.sh` | the targets on the control host; they talk to the Pi through Ansible |
| `scripts/household/backup/account.sh` | asks for the token of the account that writes the messages, checks it and puts it into the vault, beside the name of the account. `install.yml` stops when that name is walle's own. |
| `scripts/household/backup/install.yml` | puts the program, the settings, the keys and the timers on the Pi |
| `scripts/household/backup/pi/walle_backup/` | the program on the Pi, packed as `/usr/local/lib/walle-backup.pyz` by `build.sh` |
| `scripts/household/backup/pi/in_box/inside.py` | the checks that run inside the second box |
| `scripts/household/backup/pi/in_box/links.py` | names the folders of people that are links, inside the second box, and puts empty folders in their place when the owner says so |
| `scripts/household/backup/second/` | what runs on the server: `serve.sh` answers the Pi, `tidy.sh` deletes old months, `setup.sh` installs both |
| `inner/skills/care/walle-person-forget/` | walle's side of a deletion; `build.sh` packs the same scripts as `forget.pyz` into the program on the Pi, and they clean an old copy |

On the Pi: `/etc/walle-backup` holds the settings and keys, `/var/lib/walle-backup` the state and the list of deletions, `BACKUP_DIR` the restic repository. Everything belongs to root. `systemctl list-timers 'walle-backup*'` shows the timers, `journalctl -u 'walle-backup*'` what they did, and what somebody started by hand.

When the state file is lost or damaged, the next run starts a new one and tells the owner, so neither the copies nor the messages stop. The damaged one stays beside it as `state.damaged.json`.

## One night

1. Take the lock. A second run stops here.
2. Remove what a cut-off run left: old locks, copies that carry `unchecked`, half-written files.
3. Read every file of the repository and compare its bytes with its name, which is its SHA-256. `restic check` finds files that are missing. Damaged files are taken out after a second look, and the copies that lost something are marked `damaged`. The owner hears how many. Before a damaged pack goes, restic saves its good pieces. When there is no room or no time for that, the night stops and the pack stays. A disk error stops the night too, because the file may be fine at the next try.
4. Check the free space.
5. Freeze the box with a btrfs snapshot and let restic read it. The new copy carries `unchecked`.
6. Drop the snapshot, read the new files back from the disk and check that no piece is missing. Only then `unchecked` becomes `good`.
7. Look at damaged copies again: the new copy may have brought their pieces back. What is still missing is cut out of them, or restic would refuse to clean up from now on. Such a copy also carries `repaired` and never becomes good again.
8. Delete what the numbers no longer keep. Copies that are not good never count, and the newest good copy always stays.
9. Send the good copies of this month to the second place.

A file `.reserve` of 256 MiB lies in the folder of the copies. A failed run deletes it, so that there is room to clean up on a full disk. The next run creates it again.

## The second place

The Pi logs in with a key that is bound to `serve.sh`. The script knows four words: `months`, `room`, `check <month>` and `month <month>`. The last one starts `rclone serve restic --append-only`, so restic on the Pi can add files and read them, and the server refuses to change or delete one. Each month has its own repository. The server creates only the month of its own clock, and `tidy.sh` keeps the newest seven that hold a copy. It counts months and never reads dates that the Pi wrote. When a month is over, `serve.sh` takes away the right to write in it, so nothing can be added to it either. The keys of the running month are closed after its first copy.

The server takes nothing new while less than 5% of its disk are free, and ends a connection that fills it up. Reading goes on. The first copy of a month is sent in full. Later ones send only what changed. The server reads back every file of the month after each copy. Once a month the Pi also looks at all months: `restic check` finds files the server lost, and the server reads back every file itself, which finds changed bytes and costs no transfer. The Pi does that even when the test of a copy failed on the same day. It remembers which months it saw, so a month that vanishes is a find too, unless seven newer ones are there. After a find, or a search that broke off, it looks again every night until the files are back or the month runs out. `make backup-install` forgets the finds, for a server with a new disk. A night may send for ten hours at most, the hourly look for three.

## The second box

`make backup-test` and `make backup-restore` build an Incus container `walle-second` in a project of the same name. The project blocks every network card. The container starts only the base system (`systemd.unit=basic.target`, timers masked), then `inside.py` turns off every restart policy, starts Docker and starts the database alone. walle, his messengers and his timers never start. The box gets at most 1 GiB of memory and the disk limit of walle's own box. It is removed at the end, also after an error. What a killed run left is removed by the next one.

Before the checks the test rehearses a deletion: it adds an invented person to the second box and deletes them again, together with everybody on the list. That opens every file and every database of the copy, as a real restore would. When one of them cannot be searched, the test fails, and the owner hears it while walle can still repair the file.

The answer must hold all five checks. Their counts are kept: less than half of the last test is a failure, once, because an emptied walle would otherwise push out every full copy in silence.

A restore uses the same box: deletions first, then a snapshot of the clean state, then the checks. Only after that walle is stopped. The Pi reads his list of deletions once more from his disk, without following links, and stops when somebody was added meanwhile. Then it saves his state and an Incus snapshot, empties his root folder and fills it from the second box. Emptying comes first, because his disk limit counts both.

The key `user.walle-backup.restore` on the box marks a restore at work: `halted` until the Incus snapshot `walle-before-restore` is complete, then `replacing`. When a later run finds the key, it starts walle again, and after `replacing` it brings the snapshot back first. A deploy of core wipes the key, so `replacing` also stands in the state file: as long as the snapshot is there, that note counts as much as the key. The hourly look does that at the latest, and three minutes after a start of the Pi.

## Deletions

`people/<time of consent>/person.json` in walle's data holds the names and contacts of one person. `people/withdrawn.csv` holds two dates per deleted person and nothing else. The time of the consent, to the second, is the key: an old copy still holds a folder of that name, and the record in it says what to look for. The Pi reads the list every hour and before every restore, takes only lines of two dates, and keeps it on the system disk and beside the copies. When it grew, it goes to the second place within the hour. `make backup-fetch` reads the lists of all months there. The list only grows.

`forget.py` looks for the words of the record. It asks one question about each place: is it certain that this is about the person?

- **Certain** are the time of the consent, an address such as `@name:server` or `name@server`, a number with seven digits or more that is no day, and a full name in the spelling of the record. A part of a longer name or address is not certain, because that one belongs to somebody else. Such a place goes at once: the direct chat with the person, a memory entry, a line, a message, a packed log, a file or folder of that name. The folder of the person and the stored pictures and sounds go too.
- **Uncertain** is every other place, above all a first name, which can be an ordinary word or somebody else, and a number that could be a day, such as 20261223. Nothing is deleted there. `people/<time of consent>/ask.txt` lists these places for the owner, the ones in the spelling of the record first. `ask.json` beside it knows them again by a checksum. The step `answer` deletes what the owner names and leaves the rest. Until then only the record of the person stays in the folder.
- When the certain words alone would take more than a twentieth of all chat messages, they count as uncertain too, except the time of the consent. One of them is then an ordinary phrase, or the contact of somebody who has no folder.

In programs and settings only certain words go, and the answer says where another word of the person stands too. A name counts with an s at its end, unless somebody else is called that, as Jens is beside Jen. A name or contact that somebody else with a folder has too is left alone, and walle is told to look himself.

No file is left out in silence. A text with a broken letter in it is read all the same and keeps every other byte. A picture, a sound or a document that nobody can search is named in the answer, and so is a text of more than 32 MiB, which the second box has no memory for. A packed log that holds more than 32 MiB unpacked goes when its first 32 MiB name the person for certain. Otherwise it is a question for the owner, and the record stays until the answer; a packed program of that size is only named. Shorter packed files of programs that nobody can search, and such files in the folder of another person, are left out of this list. When a database cannot be opened or a file cannot be read, the others are done, the script names it, and the record of the person stays for the next try. `withdraw` and the monthly test fail then. A restore goes on and names the file, because a damaged file must not keep the whole of walle away.

A folder of a person that is a link stops the deletion, because nothing may be deleted behind a link. The monthly test names every link in `people/`, also of people on no list: once such a person withdraws, an old copy with the link could not be cleaned. In the running walle the real folder takes the place of the link. Nobody can do that inside a copy. Whether a link leads nowhere is judged as walle sees it: he has the data of the box below another folder, so an absolute link counts as good when any end of its way exists in the data, and so does a way over another link. When it leads nowhere, the restore names the way: `make backup-restore DATE=<day> LINKS=empty` puts an empty folder of the same owner in place of it, in the second box only, and runs the deletion again. The record of the person is then missing, so only the time of the consent is looked for. What names the person elsewhere comes back, and both the refusal and the answer say so. An attached disk is in no copy, so the owner has to look there himself. A link that leads to something stays, because it may be about the person: then only a copy from before the link helps, or one from after it was put right.

The sync list of the Nextcloud client, `.sync_<number>.db`, has a line of its own in the answer and is never changed. Its index needs the function `parent_hash`, which only the client knows. And a file name that is changed there would make the client bring the deleted file back. The checks in the second box read such a database page by page and leave out the comparison of its indexes.

The script searches walle's data folder and nothing else, and every answer says so. PostgreSQL holds only the database of LiteLLM. Core sets `store_prompts_in_spend_logs: false`, so it keeps which model answered when and what it cost, but no question and no answer. A name can get there by accident, for example in the text of an error. The skill has a command that counts such places. The logs of the containers are in the journal of the box and run out by themselves.

## Limits

- A copy holds the root disk of the box and nothing else. Attached disks, such as the films, are not in it. The restore plan names them.
- A copy that is older than the folder of a person cannot be matched with the list of deletions. That is why every person needs a folder before the first copy.
- The answer of the owner about uncertain places is not kept, because only two dates may stay. A restore of an old copy asks again.
- A deletion does not reach the database server, the logs of the box, or files walle keeps on other servers.
- The monthly test finds accidents. It is no proof against somebody who took over the box; the older copies are.
- The box must be a container on a btrfs pool. A virtual machine is refused.
- Copies share their unchanged files. One damaged file can damage several copies at once. The next night mends it when the box still holds the file. The second place is the answer to a dying disk.
- An old copy holds a deleted person, encrypted, until it runs out: about six months on the Pi, about seven in the second place.
- Whoever has root on the Pi can read the copies and can send bad new ones. He cannot delete or change the old ones in the second place.
