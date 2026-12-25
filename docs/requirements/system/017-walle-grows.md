# 017 - walle grows by himself

walle writes a new skill in the evening. The next morning he can do it, and nobody pressed a button in between: a program opened the pull request, GitHub ran the checks, and a second program outside his box looked at everything again before it let the skill in. A change that touches his charter, his rights or his privacy skills does not go this way. It lies in front of the owner and waits.

This page is a proposal of an agent, except for the decisions of the owner below. For the owner: [How walle grows](../../guide/growing.md). For developers: [Growing](../../../scripts/pi/grow/README.md).

## User Story

As the owner of walle, I want his own small improvements to go live by themselves while everything that protects people waits for me, so that he gets better every week and I only look at what needs me.

## Decisions of the owner (24 December 2026)

1. walle may develop himself on his own.
2. A change may go live alone when a trusted model wrote it.
3. Everything happens on walle's fork, and still a pull request goes up to the owner for each change.
4. Deterministic code does as much as possible. A model writes the skill, nothing after that needs one.

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | What is live? | A function of public facts: the owner's `main` and every open pull request of the fork that passes, joined in the order of their numbers | Two computers that do not trust each other get the same commit, letter by letter. Nobody has to believe the other. |
| 2 | How are pull requests joined? | Whole files, never lines. A file that two sides changed does not fit | Git's joining of lines depends on its version and settings, and gives a file nobody ever tested. |
| 3 | Who checks? | A service on the Pi, outside the box | walle is root in his box. A check he can change is no check. |
| 4 | How does the box take exactly one commit? | The Pi puts it into a small repository inside the loader's own clone and points only that clone to it | The loader fetches `main` as always and gets the checked commit. A fresh box has no clone, so it starts from the owner's `main`. No change in core is needed. |
| 5 | What is a quiet moment? | Hermes says in `gateway_state.json` that nobody is being answered, twice with a minute between, and no deploy runs | It needs no model, no token and no question to walle. |
| 6 | What else keeps the Pi's watcher quiet meanwhile? | The sign `walle-deploy`, the same one `make deploy-instance` sets | The watcher already knows it and restarts nothing while it stands. |
| 7 | What happens to a set that made him ill? | What was new in it stays out as long as nothing of it changes. Everything else goes on | Else one broken pull request would hold back every other one, and also what the owner closes or merges. |
| 8 | Who writes to the owner? | The Pi decides, walle's own account in his box sends | The Pi gets no token. |
| 9 | How often do both programs look? | The box every 20 minutes, the Pi every 20 minutes, 10 minutes later | With the few questions it asks, the Pi stays below the 60 an hour that GitHub answers without an account. |
| 10 | Which branch gets a pull request? | Every branch of the fork that holds something new and never had one | A pull request the owner closed is never opened again under another number. |

## Approach

```mermaid
flowchart TD
    W["walle writes a skill<br>and pushes a branch of his fork"] --> J["program in the box, every 20 minutes<br>opens the pull request, builds the live state,<br>pushes it to inner-live of the fork"]
    J --> G["GitHub runs the checks of the owner"]
    G --> P["program on the Pi, outside the box<br>builds the live state itself"]
    J --> P
    P -->|"not the same, or a rule is broken"| O["nothing changes,<br>the owner reads why"]
    P -->|"the same commit"| Q["at a quiet moment:<br>his box takes exactly this commit"]
    Q -->|"well within 15 minutes"| L["live, one message"]
    Q -->|"not well"| B["back to the last good commit,<br>one message"]
```

## Acceptance criteria

A tick means: proven with real git repositories, with stand-ins for GitHub, Incus and Hermes, and with containers. Nothing was tried on the real Pi yet.

### The live state

- [x] The same facts give the same commit in two separate clones, whatever git settings each has.
- [x] Pull requests are joined in the order of their numbers, with fixed author, date and message.
- [x] Of two pull requests that change the same file, the later one is left out and named, and the first goes live.
- [x] A pull request that the owner closes is not in the next live state.
- [x] When the owner's `main` moves, the next live state holds the new `main`.

### What passes

- [x] A pull request counts only when it is open, from the fork to the owner's `main`.
- [x] It waits until each workflow named in the rules ran green on exactly its newest commit. A green check of another app, a green run of an older commit and a run in another repository do not count.
- [x] It waits for the owner when it touches anything outside `inner/skills`, `tests/skills` and `docs`.
- [x] It waits for the owner when it touches a protected skill, a test of one, or another place that belongs to one.
- [x] It waits for the owner when it changes or deletes a test they accepted, or adds a file to a folder with such tests. Only new tests in a new folder go live by themselves.
- [x] Each folder of tests runs in a process of its own and may not change the checkout, so a new one cannot switch off the others.
- [x] It waits for the owner when a commit names no model, or one that is not on the list.
- [x] It waits for the owner when it holds a link, a submodule, a file above the size limit, or a file name that git or a terminal reads as something else.
- [x] It waits for the owner when a new skill has the name of another one, a name that differs from its folder, no name that starts with `walle-`, or a head that another program could read as another name. The same holds when a skill goes away, for a page beside the skills, and for a page that programs read as orders, such as `AGENTS.md`.
- [x] It waits for the owner when they closed the same files before, or a new skill at the same place, whatever its branch is called now.
- [x] It waits for the owner when it changes more files than the rules allow.
- [x] The rules, the protected skills and the models stand in one file, read from the owner's `main` only. A pull request that changes this file changes nothing about itself.

### In the box

- [x] The job brings the owner's `main` into the fork's `main` only when nothing of the fork gets lost, and never by force.
- [x] It opens the missing pull requests with title and text from the commits and one line that an AI made them, at most five a day. When GitHub never takes one, the next has its turn; when it wants no more questions, the job stops until its next run.
- [x] It writes only to `main` and `inner-live` of the fork, never to a branch of the owner.
- [x] It calls no model, and prints nothing when all is well.

### On the Pi

- [x] The box takes a commit only when the Pi computed the same one that `inner-live` holds. A changed `inner-live` changes nothing. When something in it made him ill before, the box takes the same without that. What the owner closed or merged does not wait for `inner-live`, so a box that shows nothing new cannot keep what they said no to.
- [x] A branch that moves between the check and the switch stops the switch.
- [x] The switch waits for a quiet moment, at most three hours, and happens at most once in six hours. The way back and `make grow-off` do not wait.
- [x] Nothing from the fork is ever run on the Pi, and no token lies there.
- [x] A box without a clone starts, with the owner's `main`.
- [x] After a switch the Pi looks for at most fifteen minutes whether Hermes is healthy and every rule and skill he loaded is the checked one. If not, the last good commit comes back by itself.
- [x] The set that failed is not tried again until one of its new pull requests changes. Meanwhile other changes come, and what the owner closes leaves.
- [x] Without internet, or when GitHub says "too many requests", everything stays as it is.
- [x] One pull request that nobody can read holds back only itself. What GitHub or the box sends cannot fill the memory or the disk of the Pi.

### For the owner

- [x] `make grow-status` says what is live, what waits and why, in plain words with links.
- [x] `make grow-off` brings back the owner's own `main` at once, also without internet, and it stays off.
- [x] `make grow-on` starts it.
- [x] One message comes when something goes live and one when something waits for them. The same thing is never told twice.
- [x] The page for the owner says that the model line is walle's own word and no proof, and against whom the check does not protect.

## Tests

`tests/pi/grow` keeps and breaks every rule once, with real git repositories on disk and a stand-in for the public pages of GitHub. `tests/pi/grow/journey` is the test from end to end: two containers without internet play the Pi and the box, and one skill goes the whole way. The steps for the real Pi stand in [grow.md](../../../tests/on-pi/grow.md).

## Left out

- A proof of which model wrote a commit. That needs signed orders, which another change brings.
- Growing in walle's forks of other projects. The skill `walle-upstream-script` is for those.
- Moving the program on the Pi to a new version by itself. `make grow-on` does it, and `make grow-status` says when it is due.
