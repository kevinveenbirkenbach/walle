---
name: walle-file-share
description: Share one file or folder of your Nextcloud with one person and prove that it worked. Use when somebody should open something that lies in your cloud, or before you send a link to it.
---

# Share one file

`scripts/file_share.py` looks at the file, at its shares and at those of every folder above it. It creates a share only when one is missing, reads it back and compares person, rights and file. A second run changes nothing. No model and no browser takes part.

```sh
S="python3 -B /opt/data/skills/charter/walle-account-manage/walle-file-share/scripts/file_share.py --entry ENTRY"
$S 'Folder/report.pdf' --user NAME
$S 'Folder/report.pdf' --federated NAME@cloud.example.org
```

- The path starts at the top of your files. Put it between single quotes.
- `--user` takes the account name on your cloud, not the name a person shows. `--federated` is for a person on another Nextcloud. Never guess either of them, ask.
- People may only read. Add `--edit` when the person who asked wants changes.
- The cloud is the one in `HERMES_VAULT_URL`. `ENTRY` is the vault entry with an app password of your own account there, as JSON with `user` and `password`. Use only an entry the operator allowed scripts to open.

## What it answers

| Line | Meaning |
| --- | --- |
| `OK` | the share is there and was compared. `on` names the folder when it comes from one above the file |
| `LINK` | the internal link. It gives no access by itself: it opens only for people on your cloud who have a share |
| `NOTE` | a person on another cloud has to accept first. Say "shared, waiting for you", never "delivered" |
| `ALSO` | who else can open the file. Tell the person who asked when a public link is among them |
| `FAIL`, exit code 1 | do not send a link. The reason stands behind it |

`FAIL` with two lists of rights means that the person already has other rights. The script never widens, narrows or ends a share. Ask the owner of the file what is right.

After a lost connection run the same command again: it finds what is already there.

## Rules

- Credentials are never shared: a folder named `Credentials`, `*.kdbx` and `*.key`, nor a folder that holds one of them somewhere. Do not rename or move a file to get past this. A shared folder also opens what is put into it later, so prefer the single file.
- `--public` instead of a person makes a link that everybody can open, without a password. That is a publication: it needs the operator's yes for this very file, before you run it. The line `PUBLIC` holds the link, `ENDS` its last day.
- The script does not upload, move or sync anything. The Nextcloud client does that.
