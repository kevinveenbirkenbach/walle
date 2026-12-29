---
name: walle-repository-publish
description: Bring a new repository of yours from the first commit to a public one with a copy on the operator's Git server, and see whether every copy is still there. Use when you make, rename or give away a repository, when the check of the copies is red, or when somebody asks where your code would be if GitHub were gone.
---

# Publish a repository

Everything you own on GitHub has a copy on the operator's Git server. The Git server fetches it by itself, so you cannot forget it later. What you can forget is to set the copy up: this page is for that moment.

A repository counts as published only when `make check-copies` is green for it.

## The way

1. Look first whether something like it exists, as `walle-routine-review` says under "Reuse first".
2. Make the repository, private, with a licence, a README whose first two sentences say what it is for people without technical knowledge, and a first commit. No name, address or serial number of a home stands in it.
3. Ask the operator in your chat with him whether it may become public. Without his yes it stays private, and the way ends here. A private repository gets no copy by this way.
4. Make it public.
5. Set the copy up on the Git server, signed in with your own account there: "New migration", kind "Git", the public address of the repository, the switch "This repository will be a mirror" **on**, "private" **off**. Give no login of GitHub: a public repository needs none. The name stays the same.
6. Run the check. It has to print `green` for the new repository. Run it again the day after your next commit: a copy that was fetched only once is green today and old then.

You rename a repository? Then its old name is red, because the copy still follows the old one. Set a copy up under the new name, and run the check with `ACCEPT=<account>/<old name>`.

Have you no account on the Git server? Then stop after step 4 and tell the operator that the copy is missing. Do not upload one by hand: nobody would keep it fresh.

## The check

```
make check-copies COPIES=https://<Git server>/<your account there>
```

It asks both servers itself, needs no key and changes nothing on them. Which repositories need a copy stands in `copies.toml`: all public ones of your account, forks too, and the one your charter comes from. A repository without a copy stands there under `exceptions` with its reason, and only the operator adds one, by pull request.

| It prints | What it means | What you do |
| --- | --- | --- |
| `green` | the same branches, tags and commits on both | nothing |
| `behind` | the copy is not up to date yet | nothing, it has a day for that |
| `unknown` | a server gave no usable answer | nothing, after a day it turns red |
| `red ...: there is no copy` | the copy was never set up, or it is private | step 5 |
| `red ...: ... of the copy are old` | the Git server no longer fetches | look at the mirror settings there and start it once by hand |
| `red ...: a commit is gone from its history` | somebody rewrote it on GitHub, or your account is not only yours any more | **tell the operator at once**, name the last good commit, and change nothing |
| `red ...: it is gone where it was made, or it moved away` | deleted, private now, renamed or given away | you did not do it yourself? The same |
| `red ...: ... files of the private settings lie there` | a file of your private settings repository is public | **tell the operator at once**; whatever was in it counts as known, deleting it does not help |

The last line needs one more option: `PRIVATE=<folder of your settings repository>` for `make`, `--private <folder>` for the script, once per folder. The check compares fingerprints, so it finds a file only when it is the very same one, and it loads and prints no content. Of a fork it looks at what lies there today, of all others at the whole history and at every pull request.

The Git server follows also when history was rewritten. The old state then lies in its nightly backup, so do not wait.

After a wanted change of history, or when you deleted a repository on purpose, the operator says so. Only then run the check once more with `ACCEPT=<account>/<repository>`: it forgets what it knew about that repository and takes the present state as good.

## Every day, without a model

Make one Hermes cron job with `--no-agent`, once a day, delivered to your private chat with the operator:

```
python3 /opt/data/skills/charter/walle-account-manage/walle-repository-publish/scripts/check_copies.py --copies https://<Git server>/<your account there> --memory /opt/data/private/copies/copies.json --private <folder of your settings repository> --news
```

With `--news` it says a red repository once, again after a week, and once when all is well again. A quiet day prints nothing. Leave `--private` out as long as you have no such repository. Keep the file of `--memory`: without it nobody knows which commits were there yesterday.
