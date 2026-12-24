# The big disk on the real Pi

Steps 1 to 4 change nothing on any disk. Step 5 erases one: choose it with care, or use `make disk-adopt` in its place.

| # | Do | Must come out |
| --- | --- | --- |
| 1 | on the Pi: `sudo apt install smartmontools rsync` | both are installed |
| 2 | `make disk-look`, type the passphrase of each disk | each disk with size, model, serial, health, free space and top folders; one line `USB case` with the mode of the switch; no file name |
| 3 | `make disk-look` again, Enter alone at each question | `stays closed, nothing was changed` for each encrypted disk |
| 4 | `make disk-prepare SERIAL=<serial>`, then type `no` | what would be lost, then `the typed serial differs; nothing was changed` |
| 5 | `make disk-prepare SERIAL=<serial>`, type the serial, write the passphrase down, press Enter | the passphrase, then `Ready: ... free at /srv/homedisk` |
| 6 | restart the Pi, `make unlock`, on the Pi: `findmnt /srv/homedisk` | one line with `/dev/mapper/homedisk` |
| 7 | `make media-copy FROM=<folder> KIND=films`, Ctrl-C in the middle, then the same command twice | first `the copy stopped`, then `OK: every file ...`, then `0 files copied` and `OK` |
| 8 | `HOME_DISK: true` as in [the guide](../../docs/household/disk.md), step 4; in the box: `ls /srv/shared/films; touch /srv/shared/films/x; ls /srv/homedisk` | your films, then `Read-only file system`, then `No such file or directory` |
| 9 | shut the Pi down, pull the disk, start and unlock it | after half a minute more than before: walle answers, `/srv/shared` in the box is empty |
| 10 | shut the Pi down, plug the disk in, start and unlock it | as in step 6, and the films are there |
