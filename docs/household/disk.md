# The big disk: films, music, games and photos

Four commands, all started on your computer. They work on the Pi over SSH, and you need its disk unlocked and running.

| Command | Does |
| --- | --- |
| `make disk-look` | shows what is on every attached disk, changes nothing |
| `make disk-prepare SERIAL=<serial>` | **erases** the disk and makes it the home for your media |
| `make disk-adopt SERIAL=<serial>` | makes a disk the home and keeps what is on it |
| `make media-copy FROM=<folder> KIND=films` | copies from your computer; `KIND` is `films`, `music`, `games` or `photos` |

## 1. Install three small programs once

On the Pi: `sudo apt install smartmontools rsync util-linux-extra`. The first one asks a disk for its health, the second one copies, the third one proves that a copy is read back from the disk. On your computer you need `rsync` too, version 3.2.4 or newer.

## 2. Look

Run `make disk-look`. For an encrypted disk it asks for the passphrase; press Enter alone to skip it. You see the free space and the size of each top folder. It never prints the name of a file.

- `health: good` is the disk's own verdict. Numbers other than 0 for replaced, waiting or unreadable sectors mean: copy what you love, soon.
- `Its journal was not replayed` means that the disk was pulled while it was in use. The newest files may be missing in the list. Do not take it for empty. For XFS this line always appears, because XFS does not tell.
- `Two disks report the same serial` can happen with a case that shows its own serial for both bays. Shut the Pi down and take the disk you do not mean out of its bay before you go on.
- Two disks with the same folders can be one btrfs mirror that Linux made. Each of them shows everything by itself, so one passphrase is enough to look.
- `USB case ...: separate` or `joined` tells how the switch on the back of the case stands. Joined means that one broken disk loses everything. Never move that switch while you still want what is on the disks: it can make both unreadable.

### Two disks as a mirror

A case with two bays can keep the same data on both disks. When one of them breaks, you lose nothing. Set this up before step 3, because the switch makes what is on the disks unreadable:

1. Shut the Pi down and switch the case off.
2. Set the switch on the back of the case to RAID 1, as the manual of the case shows.
3. Switch the case on, start the Pi and run `make disk-look`. The line `USB case` must say `mirror`, and both bays must answer with `health: good`.
4. Go on with step 3. `make disk-prepare` shows the same lines once more before it asks for the serial. The encryption lies on top, so both disks hold only encrypted data.

A mirror is no backup: what you delete is gone from both disks. Run `make disk-look` once a month. When it says `only one bay answers`, one disk is broken or loose. Your films are still there; replace that disk soon.

## 3. Make it ready

You want nothing from the disk: run `make disk-prepare SERIAL=<serial>` with the serial from `make disk-look`. It shows what will be lost and asks you to type the serial again. Leave the disk plugged in meanwhile: when it was changed, the command stops. Then it shows a second passphrase, once. Write it down on paper and put it into your safe: it opens the disk when the Pi is gone. After that it formats the disk. When something fails there, run the same command again: you get a new passphrase, and the old paper is worth nothing.

You want to keep what is on it: run `make disk-adopt SERIAL=<serial>`. It asks for the passphrase and formats nothing. Your old folders stay where they are, outside of the box. Nobody on the Pi can read more of them than before, only your own login gets a way through. Move what the box may see into one of the four folders in `shared/`, on the Pi with `sudo mv`, and make it yours with `sudo find /srv/homedisk/shared -mindepth 2 -exec chown -h "$USER" {} +`: of a file that somebody else owns, the Pi does not tell whether it was read from the disk, so `make media-copy` would not say `OK`. When the box cannot read an old file there: `sudo chmod -R a+rX /srv/homedisk/shared`.

When the disk already has a folder `shared` with other things in it, the command stops, because the box would see them. Move them on the Pi, then run the command again. `<part>` is the name in the passphrase question, for example `/dev/sda1`:

```
sudo cryptsetup open <part> move
sudo mount /dev/mapper/move /mnt
sudo mv /mnt/shared /mnt/old-shared
sudo umount /mnt
sudo cryptsetup close move
```

The commands stop when something on the Pi is in their way, and name it:

- `does not open ..., so it may be the only key of another disk` (only `make disk-adopt`): two disks have the same UUID, for example because one is a copy. Move the key to a safe place, for example `sudo mv /etc/homedisk/<id>.key /root/`. Never delete it.
- `was not written by this command`: somebody made a systemd file with the same name.
- `on the system disk is not empty`: files lie in the folder where the disk will appear. Move them away.
- `pvs is missing on this computer`: the disk holds LVM, and only that program can tell whether Incus uses it. `sudo apt install lvm2` brings it.

Both make the same folders under `/srv/homedisk`:

| Folder | Who |
| --- | --- |
| `shared/films`, `shared/music`, `shared/games`, `shared/photos` | you write, the box only reads |
| `backup` | root of the Pi only, never the box |

From now on the disk opens by itself after you unlocked the Pi. When it is missing, the start takes half a minute longer and everything else runs.

## 4. Show it to the box

1. Set `HOME_DISK: true` in `inventory/vars.yml` and run `make render`. A file from before this guide has no such line yet: add it. Without a home disk it is `HOME_DISK: false`.
2. Copy the line `shared_directory` from `inventory/live/vars/<PI_HOST>.yml` to the same place in `inventory/live/host_vars/<PI_HOST>.yml`.
3. Run `make check-inventory`, then `make deploy-pi`. The box sees the folder as `/srv/shared`.

## 5. Copy

`make media-copy FROM="$HOME/Videos" KIND=films` copies what is inside of your folder `Videos`. Stop it with Ctrl-C whenever you like. The same command goes on where it stopped. In the end it compares the checksums of all files. Delete nothing on your computer before you saw `OK`.

It never deletes and never overwrites. When a file with the same name but other content is there already, it says so and leaves it. Only one copy of each kind runs at a time, a second one is refused.

After a power cut the film that was on its way starts anew, and the piece of it stays as a hidden file with a name like `.film.mkv.aB3xYz`. You can delete that one on the Pi.

## Unplug

Never pull the disk while the Pi runs. Shut the Pi down first. If it happened: plug it in again and restart the Pi. The same helps when you plugged it in late and the box still sees an empty folder.

## Change the home to another disk

There is one home at a time. On the Pi, `sudo systemctl stop homedisk-unlock.service` closes it. Restart the box, so that it lets go of the old disk. Run `make disk-prepare` or `make disk-adopt` for the other disk, then restart the box again, so that it sees the new one. The old disk keeps its content, and you can adopt it again later.

## Lost the paper?

As long as the Pi opens the disk, you can add a new passphrase. On the Pi, `sudo ls /etc/homedisk` names the key, `<id>.key`. Then `sudo cryptsetup luksAddKey --key-file /etc/homedisk/<id>.key /dev/disk/by-uuid/<id>` asks for the new passphrase.

## Which films play

The Pi 5 has no video encoder. It cannot convert a film while you watch, so conversion stays off, and a film must come in a format your device plays directly.

**The safe choice for every device: an `.mp4` file with H.264 video (8 bit), AAC sound and subtitles as `.srt` text.**

| Format | Phones | Browsers | Projector, in Chromium on the Pi |
| --- | --- | --- | --- |
| H.264, 8 bit | yes | yes | yes, up to 1080p |
| H.265 (HEVC) | iPhone yes, Android most | Safari yes, others only on some computers | do not count on it |
| AV1 | newer ones | Chrome, Edge and Firefox yes, Safari only on new devices | small ones only |
| `.mp4` file | yes | yes | yes |
| `.mkv` file | Android yes, iPhone repacked | Chrome and Edge yes, older ones, Firefox and Safari repacked | yes, or repacked |
| AAC, MP3 or FLAC sound | yes | yes | yes |
| AC3 and E-AC3 sound | the app often, the browser rarely | Safari yes, Chrome and Firefox no | no |
| DTS sound | Android some, iPhone no | no | no |
| Subtitles as text (`.srt`) | yes | yes | yes |
| Subtitles as pictures (PGS, VobSub) | the app some | no | no |

Repacked means that Jellyfin puts the same picture and the same sound into another kind of file while you watch. That needs no encoder, and the Pi does it easily.

`ffprobe <film>` on your computer shows what a film holds. Convert it there, before you copy it.

Conversion is a right of every user in Jellyfin. In its dashboard open each user and take away two rights: audio playback that requires transcoding, and video playback that requires transcoding. Leave the third one, conversion without re-encoding: it only repacks.

## The film page

`web-app-jellyfin` in `INSTANCE_APPS` of `config.env` is prepared, but core does not allow it next to walle yet, and its `/media` cannot read `/srv/shared` yet. [Requirement 005](../requirements/005-disk.md) lists what is missing. Leave it out until then: with a new inventory `make deploy-instance` would stop with an error, and an inventory you already have would not get it at all.
