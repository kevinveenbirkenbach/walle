# Copies of walle

Every night at 22:00 the Pi makes a copy of walle: his chats, his memory, his skills, his settings and his databases. A second copy goes to another place, if you give him one. On the first day of every month a copy is really started to prove that it works. You hear from it only when something is wrong.

Is the Pi broken? Go straight to [The Pi is broken](pi-is-broken.md).

## The key

Every copy is locked with one key. It has 8 groups of 4 signs. Without it nobody can open a copy: no thief, and not you either.

- The key lies in your vault, in `inventory/live/host_vars/<PI_HOST>.yml`.
- **Write it on paper too**, and keep the paper in another place than the Pi. A fire that takes your computer and the Pi must not take the key.
- Copy the folder `inventory/live` and the file `config.env` to a USB stick and keep it with the paper. They hold everything that built your walle. The vault password is in that folder too, so whoever finds the stick can open everything: keep it as safe as money.

## Set it up once

Every command runs on your own computer, in the folder `walle`. Plan 30 minutes.

How much room do the copies need? On the data disk about as much as walle uses on the Pi now, because every day after the first adds little. On the server about six times that much, because every month starts with a full copy.

1. Connect the data disk to the Pi. Open `config.env`, copy the lines that start with `BACKUP_` from `inventory/config.env.example` into it and write the folder of the copies into `BACKUP_DIR`. The folder above it must exist.
2. Make the key and write it on paper:

   ```bash
   make backup-key
   ```

   It asks you to type the key from your paper, so that you know it is right.
3. Do you want a message when something is wrong? It comes from a chat account of its own and never from walle's, because a broken walle must not be able to silence the alarm about himself. Set `BACKUP_NEWS` to the name of the messenger, then:

   | Messenger | The account | `BACKUP_NEWS_SERVER` | `BACKUP_NEWS_TO` |
   | --- | --- | --- | --- |
   | `matrix` | Register a new user on your Matrix server. Make a room without encryption and invite only this user. | the address of the server, such as `https://matrix.example.org` | the internal room ID, which starts with `!`. Element shows it in the settings of the room under Advanced. |
   | `telegram` | The next command tells you how to make a new bot. | `none` | the number that the next command shows you. It is not your phone number. |

   Give the backup the token of the account:

   ```bash
   make backup-account
   ```

   It checks the token, never shows it and locks it with your vault password. Did you change the messenger later? Then run it again.
4. Do you have a server in another place? Write `<user>@<server>` into `BACKUP_SECOND`. The user is a new one, only for the copies. Use an address that your computer already knows from a login.
5. Install it on the Pi:

   ```bash
   make backup-install
   ```

6. Only with a second place: prepare the server. `ADMIN` is your own login there. It may ask for your password on that server.

   ```bash
   make backup-second ADMIN=<your login>@<server>
   ```

7. Tell walle: "Give everybody who said yes to being recognised a folder, with your skill forget-person." Wait until he says he is done. A copy that is older than such a folder brings the person back when it is restored.
8. Make the first copy, and send the test message if you chose a messenger:

   ```bash
   make backup-now
   make backup-news
   ```

   The first copy takes the longest, because everything is new.

## Every day

You do nothing. These commands help when you want to look:

| Command | What it does |
| --- | --- |
| `make status` | shows how old the newest good copy is, in both places, and every problem |
| `make backup-list` | lists the copies on the data disk |
| `make backup-now` | makes a copy at once |
| `make backup-test` | starts the newest copy in a second box without a network and prints what it found |
| `make backup-restore DATE=2026-12-21` | brings that day back |
| `make backup-fetch MONTH=newest` | brings the copies of the second place back to the data disk |

Seven daily, four weekly and six monthly copies stay. The newest good copy always stays.

## Bring an older day back

```bash
make backup-restore DATE=<day>
```

1. It shows what will be replaced and what will be lost. Films and other files on attached disks are in no copy and stay as they are.
2. It asks you to type the date again. Anything else stops it.
3. It starts the copy in a second box and checks it. walle keeps running meanwhile. The second box needs 1.5 GB of free memory. Is there less, because walle is busy? Try again when he is quiet.
4. It saves how walle is now, as one more copy. `make backup-list` shows it as `before-restore` for two weeks. To bring that one back, give its time too: `DATE=2026-12-21T09:15`.
5. It replaces walle and starts him. If a step fails, he is back as he was before.

People who took back their consent do not come back with an old copy. They are deleted from it before walle starts. A line that starts with `look yourself` names what the Pi could not decide alone, for example two people with the same first name: ask walle to read what he knows about them.

Can the present state not be saved, because the data disk is full or walle is too broken? Then add `SAVE=no`. Whatever walle learned since the last copy is gone for good.

### Somebody took walle over

Do not trust anything he says or saves now.

1. Stop him on the Pi: `sudo incus stop <INSTANCE_HOST> --project home-<INSTANCE_HOST> --force`.
2. Look at the list of deletions: `sudo cat /var/lib/walle-backup/withdrawn.csv`. Each line is a consent and the day it was taken back. Take out lines nobody in the house knows about, there and in `withdrawn.csv` in the folder of the copies. The server may still hold them: `make backup-fetch` says how many lines came from there, so look at the list again after it.
3. Bring back a day before it happened: `make backup-restore DATE=<day> SAVE=no`.
4. Change every password and token he used: [Revoking credentials](revoking.md).

## What a message means

| Message | Do this |
| --- | --- |
| No good copy for 36 hours | Run `make backup-now`. It names the reason. |
| The data disk holds no copies, or cannot be read | The data disk is not connected, not open or broken. Connect it, then run `make backup-now`. |
| The second place got no copy for 3 days | Is the server on and online? `make status` names the reason. Run `make backup-now` afterwards. |
| The second place holds damaged files, or lost files of older copies | The disk of the server is failing. Replace it, then run `make backup-second` and `make backup-now`. |
| The disk of the server is nearly full | Make room there. Until then the server takes no new copy, but it still gives the old ones back. |
| The test of a copy failed | Run `make backup-now`, then `make backup-test`. If it fails again, walle himself may be damaged: look at the table. Does it say that the copy holds much less than the one before? Then ask walle what he deleted. If that is right, the next test passes. |
| No copy was tested, or the monthly test did not come to its end | Run `make backup-test`. |
| The data disk is nearly full | Delete other files on it, or use a bigger disk. Never delete files in the folder of the copies by hand. |
| A restore was cut off | walle is as he was before. Run the restore again. |
| walle is not back yet | A restore was cut off and the Pi could not undo it. It tries again every hour. The message names the reason. |
| The list of deletions could not be read | Tell walle to look at `people/withdrawn.csv`: every line is two dates and nothing else. |
| Very many people took back their consent at once | Is that right? If not, somebody else may be giving walle orders: see above. If yes, run `make backup-install` to clear the message. |
| The newest copy lies in the future | The clock of the Pi was wrong. Connect the Pi to the internet; the next night puts it right. |

A problem is told once, and again every week while it lasts. `make status` shows it all the time, with the reason. It asks the Pi and not the messenger, so look at it once a month. Run `make backup-news` on that day too: when no test message arrives, the account lost its token, and `make backup-account` with a new token and `make backup-install` mend it.
