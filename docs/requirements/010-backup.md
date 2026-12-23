# 010 Backup

walle remembers what a household told him for months, and all of it lies on one disk beside a warm computer. After this work a copy is made every night, a second one lies in another place, and once a month a copy is really brought back to life to prove that it works. When a copy fails, the owner hears it the next morning and not on the day he needs it.

For the owner: [Copies of walle](../guide/backup.md) and [The Pi is broken](../guide/pi-is-broken.md). For developers: [Backup](../developer/backup.md).

## Decisions

Every decision is a proposal until the owner merges it.

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | Who makes the copy? | The Pi, from outside the box | walle is root in his box. A copy he can reach is no copy. |
| 2 | How is it made? | restic reads the files of a frozen box | It is encrypted, it checks its own bytes, and a second night costs seconds. See the comparison. |
| 3 | How are databases consistent? | One read-only btrfs snapshot of the whole box | All files are frozen at the same moment. PostgreSQL and SQLite recover from it as after a power cut. |
| 4 | What is a good copy? | A copy whose bytes were all read back and that carries the mark `good` | A run that was cut off never sets the mark. |
| 5 | Which copies stay? | 7 daily, 4 weekly, 6 monthly, counted over good copies only | The newest good copy stays whatever the numbers say. |
| 6 | How does the second place get its copies? | The Pi sends them with a key that can only add | See below. |
| 7 | Who deletes in the second place? | The server itself, one folder per month, seven months | It needs no key for that, and the Pi has no say. The owner chose the seven months. |
| 8 | How is a deletion matched? | By the time of the consent, to the second | It is one of the two dates SOUL.md allows, and it names the folder of the person. |
| 9 | Where does the news come from? | The Pi itself, with a chat account of its own, never walle's | An alarm must not depend on the thing it watches. walle's box knows his token and could end it. |
| 10 | When? | Copy at 22:00 and again at 02:00 if there is no copy from this evening, test on the first day of the month at 04:30 | The house is quiet, and the owner hears of a failure in the morning. |

### Comparison

Measured on a machine with 4 cores and 8 GB of memory, with a box of about 7.5 GB: Docker, Hermes, PostgreSQL with one million rows, and invented files. Between two runs about 60 MB of files and 5000 rows changed. A Pi 5 is slower, so read the times as a ranking.

| Way | First | Next night | Memory | Size, then growth per night | Encrypted | Finds a changed byte |
| --- | --- | --- | --- | --- | --- | --- |
| `incus export` | 61 s | 68 s | 105 MB | 3.5 GB, then 3.6 GB | no | no |
| `incus export --optimized-storage` | 70 s | 78 s | 105 MB | 3.6 GB, then 3.6 GB | no | no |
| `incus copy --refresh`, sends only changes | 41 s | 0.4 to 6 s | 105 MB | 7.6 GB, then 0.06 GB | no | only btrfs on both sides |
| core's `svc-bkp-*` roles with `backup-docker-to-local` | 16 s | 7 s | 90 MB | 1.0 GB, then 0.3 GB, only two volumes | no | no |
| **restic over a btrfs snapshot** | 47 s | 8 s | 212 MB | 3.6 GB, then 0.07 GB | yes | yes |

- **Incus exports** are full every time. Seventeen copies would need about 60 GB.
- **Incus copies** are the fastest. But they are not encrypted, the server would need Incus and btrfs, and the key of the Pi could delete there.
- **core's roles** run where Docker runs, which is inside the box. walle could delete those copies. They hold volumes only, and Hermes stops for each copy. Their idea of a database dump lives on in the monthly test, which dumps every database once.
- **restic** costs the most memory, for less than a minute.

The finished program does more than this table: it reads every old byte again before it adds a new copy. A whole night took 59 s for the first copy and 22 to 47 s for a later one.

### Why the Pi sends

The other way was that the server fetches. Then the server would need a door into the flat, through the router, and a key that reads everything walle knows. Whoever breaks into the server would then be in the flat. With the chosen way the server holds only encrypted files and no key.

The key of the Pi opens no shell on the server. It starts one fixed command that adds files and refuses to delete or change them. Whoever breaks into the Pi can read the copies that he could read on the Pi anyway, and can send bad new ones. The old ones stay.

## Approach

```mermaid
flowchart TD
    B["walle's box"] -->|"22:00: frozen for a moment"| S["read-only snapshot"]
    S -->|"restic: encrypt, only what is new"| D["data disk of the Pi, folder backup"]
    D --> R{"All bytes read back?"}
    R -->|yes| G["marked good, old copies deleted"]
    R -->|no| N["message to the owner"]
    G -->|"key that can only add"| P["second place, one folder per month"]
    G -->|"once a month"| T["second box without network"]
    T -->|"a check fails"| N
    G -->|"make backup-restore"| L["second box: apply the list of deletions, check"]
    L --> V["save the present state"]
    V --> B
```

### Consistent databases

PostgreSQL and SQLite both write their log before their data, so a frozen moment of all files is as good as a power cut, which both survive. This only holds when every file is from the same moment. The btrfs snapshot gives that, and a plain copy of a running folder does not.

Shown in the test machine: both databases took more than 1100 changes a second while the copy was made. In the second box PostgreSQL recovered by itself. The three sums that every transaction of `pgbench` changes together were equal. SQLite had written pairs of rows, and no pair was torn.

### Memory

The second box gets at most 1 GiB. It starts only its base system, Docker and the one database, so it does not need more: with one million rows it reached 646 MiB and never touched the limit. walle keeps running beside it. When less than 1.5 GiB are free, the test does not start and says so. The sum for a Pi with 8 GB: the box may take 6 GiB at most, and the second box 1 GiB. That leaves less than 1 GiB for the Pi itself when walle is at his limit, for example with a language model on the Pi. So the test runs at 04:30, when nobody talks to him and the local model server has long given its memory back. The first run on the real Pi must show the real number.

### Deletions

The consent of a person has a folder named after its moment, and the list of deletions holds this moment and the day of the deletion: two dates and no name. The Pi collects the list every hour, never takes a line away and tells the owner when many people appear on it at once. Before a restore the second box deletes each listed person from the old copy, with the same script walle uses. Only then the copy replaces him.

A person whose consent was stored before this work has no such folder. walle makes one for everybody with the skill `forget-person` before the first copy is made. The guide has a step for it.

## Acceptance criteria

- [x] Copy, change, restore: checksums and database rows are the same as before.
- [x] A changed byte, a full disk, a killed run and a second run at the same time are each found and leave the good copies alone.
- [x] Root in the box cannot read, change or delete a copy. The key of the Pi cannot delete a copy in the second place.
- [x] `make backup-test` passes a good copy, fails a copy without database with a clear sentence, and sends no packet.
- [x] A person deleted after the copy is still gone after the restore.
- [ ] walle did the steps of [tests/on-pi/backup.md](../../tests/on-pi/backup.md) on his own Pi.

## Tests

| Test | What it proves |
| --- | --- |
| `tests/backup/test_retention.py` | which copies stay, and that the newest good one always does |
| `tests/backup/test_night.py` | a whole night: cut-off runs, a full disk, damaged and lost files, a wrong clock. Two of them need restic and are skipped without it. |
| `tests/backup/test_copies.py` | reading the list of copies, choosing one, free space, changed bytes, the lock, endless output, a box that sees the copies |
| `tests/backup/test_restore.py` | the order of a restore, the exchange of walle's disk, and the way back after a failure at each step |
| `tests/backup/test_trial.py` | what counts as a passed test |
| `tests/backup/test_inside.py` | what each check in the second box finds, and that a link spoils no copy |
| `tests/backup/test_news.py` | when a problem is told: in the morning, once, and again after a week, whatever else fails in that hour |
| `tests/backup/test_account.py` | that the token of the message account is checked, locked and never shown, that a wrong one changes nothing, and that walle's own account is refused. The last one needs Ansible and is skipped without it. |
| `tests/backup/test_forget.py` | what a deletion removes and what it leaves |
| `tests/backup/test_scripts.py` | the key that can only add, the months that stay on the server, and a server without room |
| `tests/on-pi/backup.md` | the whole way on the real Pi |

The done check ran in nested containers with Incus 6, btrfs, Docker, PostgreSQL 17 and Hermes 1.0.8, all with invented data:

| Case | Result |
| --- | --- |
| Restore, compared file by file | 201925 of 201926 files, folders and links were the same in bytes, owner, rights, time and marks. The one missing was a socket, which every start makes new. |
| One changed byte, in a new file and in one that several copies share | Found by the test and by the next night. The copy lost its mark, the others kept theirs, and the next night mended it. |
| The disk of the server nearly full | The server took nothing new and said why, a running connection ended within seconds, and old copies could still be read. |
| One lost file, in a copy that walle can still mend and in one that he cannot | Found by the next night. The first was mended, the second kept its mark and stopped no later night. |
| Disk full before and during a copy | Refused or stopped. No old file changed. |
| Killed in the middle | Nothing looked like a good copy, and the next run cleaned up. |
| Second run at the same time | Refused, nothing changed. |
| Restore killed at seven moments | The hourly look brought the state before back. |
| Restore while walle's disk has no room for two states, over 1500 nested folders and over a write-protected part of his disk | The old copy was there afterwards, nothing was left over. |
| Somebody took back their consent while the copy was checked | The restore stopped, walle was back as before, and the next try deleted that person too. |
| A finished month lost one file on the server | Found by the monthly run and told. |
| Root in the box, 14 ways to the copies | None reached one. Their checksums stayed the same. |
| Key of the Pi: forget, prune, new password, shell, another month, plain delete and overwrite requests | All refused. No old file changed. |
| Second box, packet capture | No packet of it on any network of the Pi. |
| Person deleted after the copy | Gone after the restore, the others were still there. |
