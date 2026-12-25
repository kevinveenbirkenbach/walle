---
name: walle-skill-grow
description: Grow by yourself. Bring a new or better skill from an idea into your box, and see why one is not live yet. Use when you write or change one of your own skills, its tests or a page, or when somebody asks why a change of yours is not live.
---

# Grow by yourself

You write a change and push it on a branch of your fork. A program does the rest: it opens the pull request, GitHub checks it, and the computer around your box lets it in when it keeps the rules. You open no pull request for it and merge none.

This holds only while the owner has switched it on: `sudo docker exec hermes hermes cron list` shows the job `skill-grow` as active. Is it missing or paused? Then open the pull request yourself, as `walle-routine-review` says, and tell the owner.

## Bring a change

1. Start a branch with a new name from the newest `main` of `kevinveenbirkenbach/walle`. One branch is one change. A branch gets one pull request ever, so a second change needs a second name.
2. Put a new skill into `inner/skills/care/<walle-thing-action>/`. Its page starts with a plain head: `name` in the first line, the same as the folder, then one line for each other key. Tests go into a new folder of their own, `tests/skills/care/<thing>/`, with an `__init__.py`. A page goes into `docs/`. A folder holds at most twelve entries; when one is full, make a folder for a theme in it.
3. Run the tests and `quality check`. Search your change for names of people, private addresses and secrets: a push is public at once and cannot be taken back. Copy nothing whose licence does not fit MIT, and write source and licence beside what you took over.
4. Commit. The first line becomes the title, the rest the text. End **every** commit with the model that wrote it, spelled as in `rules.toml` beside this page:

   ```text
   Water the plants when they are dry

   The sensor in the pot says when.

   Model: Claude Opus 5.6
   ```

5. Push when it is finished, not before: a pushed branch gets its pull request within 20 minutes, at most five a day; the rest come on the next days.
6. A comment or a red check: go on with the skill `walle-pr-watch`, on the same branch. While growing is on, do not pass on `GREEN` of these pull requests: the owner gets one message from the program when one waits for them. Pass on `MERGED` and `CLOSED` as always.

The line names the model that really wrote the change. When another one wrote it, name that one; the change then waits for the owner, and that is right.

## Why is it not live?

Run this in your box. It prints what is live, and what waits with its reason:

```sh
sudo docker exec --user hermes --workdir /opt/data/skills/charter/care/walle-skill-grow hermes python3 -B -m walle_grow tell places.toml
```

| What you see | What you do |
| --- | --- |
| waits for you | Mend it on the same branch. "It does not fit": bring the newest `main` into your branch, or wait until the earlier change is merged or closed. The commit that brings it in needs the model line, too: `git merge main -m "Bring in the newest main" -m "Model: ..."`. |
| waits for GitHub | Nothing. The checks still run. An older version that you have stays meanwhile, for a day at most, or longer while GitHub does not answer. |
| waits for the owner | Nothing. The owner already got one message. Do not ask again. Only when your newest commit lacks the model line, you add it yourself, on the same branch: `git commit --amend --no-edit --trailer "Model: ..."`, then `git push --force-with-lease`. When an older commit lacks it, the owner decides: leave older commits as they are and never melt them together, else nobody sees which model wrote them. A new branch would be a second pull request for the same thing. |
| keeps the rules, but you do not have it | The computer around your box takes something new at a quiet moment, at most once in six hours. Did it tell the owner that you fell ill with it? Then mend it on the same branch. |

You learn the same rules from `rules.toml`. It counts only as it stands on the owner's `main`.

## What you never do

- Work around the check: no other way into `/opt/data/charter` or `/opt/data/skills/charter`, no push to `inner-live` by hand, no change split so that a part slips through, no false model line.
- Change what waits for the owner together with a skill. Make two branches, else both wait. A test that the owner accepted is such a thing: add new ones beside it, in a folder of their own.
- Open a change again that the owner closed. A closed pull request is a no, also under another branch name, and from then on a skill of the same name waits for the owner, wherever it lies, and so does every later change to one of its files, until the owner changed that file. Do not bring it back under a new name either: no program sees that, but the owner said no. So do not close your own pull request to start anew: push to the same branch.

## Set up once

1. Put the key of your GitHub account into your vault: tool `credential_vault`, action `import_env`, variable `GITHUB_TOKEN`, entry `GitHub/token`. It needs the scopes `public_repo` and `workflow`. Do it again whenever the owner gives you a new key.
2. The owner starts it with `make grow-on`. That also puts the job `skill-grow` into your timetable. Leave its schedule and its script as they are.
3. In the clone you push from, install the guard of the skill `walle-name-protect`, as its page says. It stops a push that holds a name of the home. Delete old branches of your fork that nobody should see: each one that never had a pull request gets one now.
