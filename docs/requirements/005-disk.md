# 005 - One home for films, music, games and photos

## Story

A big disk hangs on walle's computer and nobody uses it, because nobody remembers what is on it. After this work one command shows what is there without changing a bit, and a second one makes it ready, but only after the owner typed its number. Films, music, games and photos then have one home that the film page, the games and the photo frame share.

## What exists

- The Pi starts from an encrypted disk. walle lives in an unprivileged Incus container on it, the box. He is root in there.
- Two more disks were seen, each about 1 TB and encrypted. They sit in a USB case with two bays (chip ASM1352R). A switch on the case can join both into one disk.
- Core's role `svc-virt-incus` can hand exactly one folder of the Pi to the box: `shared_directory`.
- `scripts/pi/run.sh` runs commands on the Pi through Ansible, without a terminal. A passphrase or a typed serial needs one.

## Decisions

Each one is a **proposal** until the owner accepts it.

| # | Proposal | Why |
| --- | --- | --- |
| 1 | Only `shared/` goes into the box. `backup/` lies next to it and stays outside. | walle is root in his box. Whoever takes him over could delete every backup he can reach. A folder he cannot see is a folder he cannot delete. |
| 2 | The box reads `shared/` and cannot write it. Films arrive with `make media-copy`. | The film page, the games and the photo frame only read. A mistake in the box then costs no film. One flag in `access.yml` changes it. |
| 3 | ext4 inside LUKS2, over the whole disk. | The Pi starts from ext4, so its tools and drivers are there. Its journal survives a pulled cable. It can be looked at without a journal replay. btrfs would find a rotten film, but could not repair it on one disk. |
| 4 | The key is a random file on the encrypted system disk. A second passphrase is shown once. | The disk opens by itself, but only after the system disk was unlocked. When the Pi is lost, the passphrase in the safe still opens the disk. |
| 5 | Own systemd units instead of lines in `/etc/crypttab` and `/etc/fstab`. | A wrong line in those files can stop a Pi that nobody has a screen for. Our units are wanted, never required. |
| 6 | The folder `/srv/homedisk/shared` also exists on the system disk, empty and closed for writing by the box. | Incus refuses to start a box whose folder is missing. With it, the box starts without the disk and sees an empty folder. |
| 7 | One home at a time. The second disk stays as it is. | `make disk-look` shows it. What happens to it is a decision for later. |
| 8 | `make disk-adopt` takes only encrypted disks with ext4, xfs or btrfs. | The disk leaves the house one day. And only these file systems keep the owners the box needs. |
| 9 | `make disk-adopt` refuses a disk whose `shared/` holds anything but the four media folders. | The box would see it without anybody having decided so. |
| 10 | The commands bring their code along and leave nothing on the Pi but the key, three unit files with their links, and an empty folder for the time without the disk. | Nothing on the Pi gets old. |
| 11 | A key is never replaced, and a file these commands did not write is never changed or removed. They stop and name it. | The key can be the only way into another disk. What the file is for only the owner knows. |
| 12 | A disk that was adopted keeps out whoever it kept out before. Only the owner's login gets a way through, because it copies the films. | Old letters on it must not become readable for others on the Pi. The owner's login has `sudo` and could read them anyway. |
| 13 | Two equal disks become a mirror through the switch of the case, not through Linux. The encryption lies on top. | The owner wants a mirror. The case can do it, so there is nothing new that must start before the disk opens. The commands show the mode and the health of both bays before they erase anything. |

## Approach

```mermaid
flowchart TD
  look["make disk-look"] -->|read-only, no journal replay| report["Size, health, folders, free space"]
  report --> choice{"Keep what is on it?"}
  choice -->|no| typed{"Serial typed again?"}
  typed -->|differs| nothing["Nothing was changed"]
  typed -->|same| prepare["make disk-prepare: LUKS2, ext4, key, second passphrase"]
  choice -->|yes| adopt["make disk-adopt: adds the key"]
  prepare --> home["/srv/homedisk on the Pi"]
  adopt --> home
  copy["make media-copy"] -->|new files, checksums| shared
  home --> shared["shared: films, music, games, photos"]
  home --> backup["backup: root of the Pi only"]
  shared -->|shared_directory, read-only| box["walle's box: film page, games, photo frame"]
```

| File | Does |
| --- | --- |
| `scripts/pi/terminal.sh` | brings a tool to the Pi, runs it in this terminal and removes it |
| `scripts/pi/homedisk/look.py`, `contents.py`, `attached.py`, `hardware.py` | what is attached and what is on it, how healthy it is, how the case is switched |
| `scripts/pi/homedisk/choose.py` | every refusal about a disk |
| `scripts/pi/homedisk/prepare.py`, `adopt.py`, `home.py` | erase and encrypt, take over, mount and folders |
| `scripts/pi/homedisk/units/` | open and mount after the start |
| `scripts/pi/media-copy.sh` | copies from the laptop |
| `make/walle-disk.mk` | the four commands |

### User ids

An unprivileged container sees shifted owners: its root is a high number on the Pi. The commands ask Incus for that number. The four media folders belong to it, and to the group of the owner's login on the Pi. So the owner copies over SSH without root, and the box reads. `shared/` itself and `backup/` belong to root of the Pi.

### Reading without writing

A read-only mount is not enough: ext4 replays its journal even then. So the disk is closed for writing in the kernel (`blockdev --setro`), opened with `cryptsetup --readonly` and mounted with `ro,noload`, or with the same option of xfs and btrfs. When a journal waits, the report says that the newest files may be missing.

An LVM group that lies on more than one disk is not started, because that could change what runs on the other one. A volume with a snapshot is shown as one volume, because its inner parts look empty.

### The same disk until the end

Between the question and the answer somebody can pull the disk and plug in another one. Its name, size and even its serial can be the same, because many cases show their own serial. So the command keeps the disk open from the first look on. A new USB disk then gets another name. After the answer it compares everything again: the number the kernel gives to each disk only once, the partitions, the labels, and the first and last MiB. Any difference stops it.

### What Incus uses

Incus can name a disk by its path, UUID or label, by its two device numbers, by the name of an LVM group or a ZFS pool on it, by its SCSI device or by the USB case it hangs in. All of them count. A disk with LVM is refused when `pvs` is missing, because then nobody can tell.

### What a disk says is only data

Labels, folder names, models and even the UUID in an encryption header are free text that somebody else may have written. Names are cleaned before they reach the terminal. A UUID that is none stops the command, because it would become a path. A link to a folder inside a media folder, or another disk mounted there, stops the copy, because it could lead elsewhere.

### The switch of the case

Its mode cannot be asked for, so it is measured. Two disks on one case are separate. One disk is joined when it is bigger than the smallest disk that answers from a bay, else it is a mirror. No command changes the switch. On the real case this is still untested.

## What core still needs

Checked on the branch `feature/walle` of core at `24c8a19b`. The inventory templates offer `web-app-jellyfin`, but the film page stays off until core has these changes:

1. The film page reads its volumes from the role alone, so no inventory can point `/media` to `/srv/shared`. The role needs a key for the source and a read-only bind.
2. `svc-ai-robot` refuses every other web app next to the agent. It needs a list of allowed neighbours.
3. Conversion is a right of each user in Jellyfin, not a switch of the server. The role should take the two rights to transcode video and sound from every user, as it does for its own service account.

## Acceptance criteria

### Look

- [ ] Every disk but the system disk is listed with size, model, serial, health, partitions, encryption and file system.
- [ ] An encrypted one asks for its passphrase in the terminal. A wrong one is said and asked again, Enter alone skips it.
- [ ] It prints free space and the size of each top folder, no file name and no name below.
- [ ] Each disk of a btrfs mirror shows its folders by itself, also when the other one stays closed or is missing.
- [ ] The disk has the same sha256 before and after, also with an open journal.
- [ ] The mode of the case is named and never changed.

### Prepare and adopt

- [ ] The system disk, a mounted disk, a disk Incus uses, an open disk, a missing, wrong or doubled serial and a run without a terminal are refused, each with one sentence.
- [ ] What will be lost and the mode of the case are shown. Only the same serial, typed again, goes on. There is no force flag.
- [ ] After a restart the disk opens and mounts by itself, also under another device name.
- [ ] With the disk missing, the Pi, Incus and the box still start.
- [ ] The second passphrase opens the disk and is stored nowhere. It is shown as soon as the disk knows it, before anything else can fail.
- [x] Another disk that takes the place of the chosen one while the owner types is not touched.
- [ ] The key lies on an encrypted disk, and an old key stays as it is. A systemd file of somebody else stays too.
- [ ] While the disk is missing, the box sees an empty folder and nothing of the system disk.
- [ ] `make disk-adopt` keeps every file and formats nothing. Outside of `shared/` nobody but the owner's login gets to read more of the old files than before. It refuses a disk with a copy of itself next to it.
- [ ] Ctrl-C at any moment, once or twice, a lost connection or a damaged file system leaves no disk open and hides no other disk.
- [ ] The box reads `shared/`, cannot write it, and does not see `backup/`.

### Films

- [x] `make media-copy` can be stopped and continued, compares checksums, never deletes and never overwrites, also not when two run at the same time. A second run copies nothing.
- [ ] It says `OK` only when the films are on the disk and not just in the memory of the Pi, and the comparison surely reads them from there.
- [x] The docs say which formats play directly on phones, browsers and the projector.

## Tests

| Test | Shows |
| --- | --- |
| `tests/household/disk/test_choose.py` | every refusal about a disk |
| `tests/household/disk/test_home.py` | nothing depends on the disk, who gets into which folder, where the key may lie, what is never replaced |
| `tests/household/disk/test_change.py` | only the same serial on the same disk erases, the passphrase is shown in time, keys stay |
| `tests/household/disk/test_terminal.py` | no run without a terminal, only the own folder is removed |
| `tests/household/disk/test_case_and_health.py` | the mode of the case, the verdict on a disk, names that cannot steer the terminal |
| `tests/household/disk/test_on_loop.py` | look, prepare and adopt on loop devices, sha256 before and after; needs root and the device mapper |
| `tests/household/disk/test_templates.py`, `tests/check/test_check_inventory.py` | the box gets `shared/` read-only and nothing above it |
| `tests/household/disk/test_copy.py` | stopped in the middle, continued, same checksums |
| `tests/on-pi/walle-disk.md` | the owner's run on the real Pi |

## Ruled out

- Downloads of films or music, torrents.
- Formatting without the typed serial, also with a force flag.
- Changing the switch of the case, or making one disk out of two.
- Conversion of films. The Pi 5 has no video encoder.
