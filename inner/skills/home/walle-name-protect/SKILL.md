---
name: walle-name-protect
description: Keep the names, addresses and numbers of the people around you out of everything that becomes public. Use when a push ends with "STOP, nothing was sent", before you post a pull request, an issue or a comment, when you learn the name of somebody new, and once to set the guard up.
---

# Keep names private

GitHub is public and forgets nothing: a name in one commit stays readable after you change the file, and often after you delete the branch. So a guard reads every push before it leaves your box and stops it when it finds a word from your private list.

## Set up once

1. Write `~/.config/walle/private-words.txt`, readable by you alone (folder `700`, file `600`). One entry per line: first name, last name, nickname and account name each on a line of its own, then the street, phone number and mail addresses of this home. Enter everybody who lives here. The guard finds a line also without its accents and dashes, and with `ue` for `ü`. The list knows no comments: every line is searched. Enter a visitor only by the name you know, and take it out once nothing about the visit waits to be published.
2. Leave out what is public anyway, such as your operator's name in SOUL.md and your own account.
3. Put the guard into every clone you have and every clone you will make:

   ```sh
   python3 ~/.hermes/skills/charter/home/walle-name-protect/scripts/private_words.py --words ~/.config/walle/private-words.txt install /srv/hermes-local
   ```

Run it again after you changed `core.hooksPath`, and whenever it changed itself. A line with `is not guarded` or `is another hook` names a clone whose pushes nobody reads: do not push from it before you repaired that.

The list is private data itself: never in a repository, a chat, a log or your memory, and used for nothing but this guard. Add a new person the day you learn the name. Tell each person that the list exists and what it is for, and take out whoever does not want to be on it; then write nothing about that person at all.

## When a push stops

The guard names the place and the line of your list, never the word:

```text
3f7d45c93dd0 docs/story.md: word 4
STOP, nothing was sent.
```

1. Look up the line in your list and open the place it names.
2. Write it without the person: "somebody in the household", or leave it out.
3. A later commit that removes the word is not enough, because the earlier one is published with it. Rewrite the commits of your branch that nobody has yet.
4. Push again. Never use `--no-verify`, and never shorten the list to get through.
5. Is the word already public? Do not name it anywhere. Tell your operator in your chat with him which page it is; only GitHub Support can remove an old page.

A line that ends with `no text` names a picture, a pointer of Git LFS or another file the guard cannot read, and the push stops there too. Open every one of them yourself: faces, screens and the data inside a photo count too. Is nothing private in them? Then push again as the last line of the guard says, with `WALLE_LOOKED=<commits>` in front of the command. Never set it for a file you did not open.

Does the push stop for a word in an old commit that is public there already? Your clone does not know the newest state of that place. Run `git fetch` and push again. When you push to another address than you fetch from, fetch all branches of that address: `git fetch <address> '+refs/heads/*:refs/there/*'`.

Does the guard say that git would ask another place, even after a new set-up? One of these is the cause:

- You joined the guard with another hook by hand. Open that `pre-push`, change `push "$1"` to `push "$2"` and leave the rest as it is.
- A remote has the address of this push as its name: `git remote` lists it. Rename it.
- A rule sends the address on to another place: `git config --get-regexp '^url\.'` lists it. Take the rule out that names this address.

## Before you post text

A title, description or comment does not pass through git. Write it to a file, read it with the guard, then post that file:

```sh
python3 ~/.hermes/skills/charter/home/walle-name-protect/scripts/private_words.py --words ~/.config/walle/private-words.txt text body.md
```

Do the same before you send files past git, for example through the GitHub API.

## What it cannot do

It knows only the words on your list, and it reads text: letters of another alphabet that only look the same, a word cut into pieces by a program, and anything in a picture stay unseen. A story that everybody recognises without a name is still about that person: ask them first.
