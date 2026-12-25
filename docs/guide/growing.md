# How walle grows

walle can write a new skill for himself, and it goes live without you when it keeps your rules. What touches his charter, his rights or a skill that protects people waits for you. One command switches it off, and he is back at what you accepted yourself.

Each change is a page on GitHub, called a **pull request**. The green button **Merge** means yes, and **Close** means no. Your `main` is the version you said yes to.

## The picture

```mermaid
flowchart TB
    skill["walle writes a skill"] --> look{"Does it keep<br>your rules?"}
    look -- "yes" --> live["He has it,<br>one message to you"]
    look -- "no" --> you["It waits for you,<br>one message to you"]
    you -- "you say yes" --> live
    you -- "you say no" --> gone
    live -- "you close it,<br>or he falls ill" --> gone["It is not in him"]
```

**At any time:** `make grow-off` stops all of it, and he has only what you accepted.

Two programs look at every change: one on GitHub, and one on your small computer, outside his box.

## What comes by itself, and what comes to you

| It comes by itself | It waits for you |
| --- | --- |
| a new skill, or a better one | his charter `inner/SOUL.md` and the list of what his box may reach |
| new tests in a new folder | a test you accepted, when he changes or deletes it |
| pages in `docs` | the skills that protect people and orders, and the skill for growing itself |
| | a skill that goes away, or one whose name could hide another |
| | the pages that promise something to guests |
| | everything else in this repository: programs, settings, checks |

It comes only when all checks on GitHub are green, and when every part says which AI wrote it and that AI is on your list. Red checks wait for walle, not for you.

Pages and tests change nothing in walle himself, so nobody writes to you about them. They reach your own `main` only when you merge them.

Your rules stand in one file: [rules.toml](../../inner/skills/care/walle-skill-grow/rules.toml). Only the version on your own `main` counts, so walle cannot loosen them for himself. Does walle get a new AI? Add its name under `models` there, or all his changes wait for you.

## Start it

You need walle as in [Build your own walle](setup.md), with his own [GitHub account](extras.md#8-optional-let-the-agent-work-on-github) and his [vault](extras.md#9-optional-hand-the-agent-your-keepass-database). The walle repository on GitHub must be yours, because you say yes and no there. Its name and the one of walle's copy stand in [settings.toml](../../scripts/pi/grow/settings.toml) and [places.toml](../../inner/skills/care/walle-skill-grow/places.toml); if yours have other names, change both files and bring them to your `main` on GitHub.

1. Delete old branches of walle's copy on GitHub that nobody needs: each one that never had a pull request gets one now, five a day. Then get the newest version of this folder with `git pull`. In `inventory/vars.yml`, `WALLE_INNER_SOURCE` must be `upstream`. If you have to change it, follow [Choose the inner source](../developer/configuration.md#choose-the-inner-source).
2. Say where he writes to you, and start. He restarts once, so do it when nobody talks to him. It can take 20 minutes; leave the window open.

   ```bash
   make grow-on NEWS=matrix
   ```

   With Telegram write `NEWS=telegram`. The messages come from walle's own account, into the chat you made his home with `/sethome`.
3. Write to walle: "Put your GitHub key into your vault, as your skill walle-skill-grow says." GitHub allows one free account for programs for each person, and you answer for what it does. The key needs the scopes `public_repo` and `workflow`. It ends after 90 days; then run `make setup-github` again and write him the same sentence.
4. Look at it after an hour:

   ```bash
   make grow-status
   ```

## What you do from then on

- **He writes that something is new.** You need to do nothing. Do you like it? Merge it, and it is yours for good. You do not? Close it, and it leaves him within about six hours. That skill does not come back by itself, also not under another name: a new try waits for you.
- **He writes that something waits for you.** Open the link and decide: merge it or close it. Nothing happens until then, and there is no hurry. If walle changes it so that it keeps your rules, it comes by itself.
- **He writes that something made him ill.** Do not merge it, or he falls ill again. Close it, or let him mend it first. Everything else goes on meanwhile.
- **Nobody writes to you** when something waits for walle or for GitHub. `make grow-status` shows it. Look there too when he has been silent for long.

New things come at a quiet moment, and **at most once in six hours**, so that he does not restart all day. That is also true for what you close and for what you merge. After a quiet day a change is live within about an hour.

After a switch he has 15 minutes to get well. If he is not well by then, he goes back to what he had before, by himself. What was new stays out until walle has mended it or you close it.

## Stop it

On your own computer:

```bash
make grow-off
```

He goes back to your own `main` at once and stays there, also after a restart or a deploy. It works without internet, too. `make grow-on` starts it again.

## What this does not do

- **It does not prove which AI wrote something.** The line with the model is walle's own word.
- **It does not stop somebody who already rules his box.** Whoever does that can change what is in there without asking this program, and `make grow-off` is not enough then: pull the plug. As long as he does not have the password of your home WiFi they cannot reach your other computers from there, but they can send things to the internet. See [What walle may do](what-walle-may-do.md#how-to-stop-him).
- **It does not read a skill and understand it.** It looks at places, names, tests and checks. When somebody talked walle into a bad skill that keeps all your rules, it comes. Close it then.
- **What it helps against:** honest mistakes, and a weaker AI as long as it gives its name. Text in a change that wants to give orders gives none: no program here obeys it.

The page for developers: [Growing](../../scripts/pi/grow/README.md).
