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
| 7 | What happens to a set that made him ill? | Its parts come once more in halves, until one makes him ill alone. That one stays out until it changes; when others still waited, it gets one more try each time one of them came. Everything else goes on | Else one broken pull request would hold back every other one, and also what the owner closes or merges. |
| 8 | Who writes to the owner? | The Pi decides, walle's own account in his box sends | The Pi gets no token. |
| 9 | How often do both programs look? | The box every 20 minutes, the Pi every 20 minutes, 10 minutes later | With the few questions it asks, the Pi stays below the 60 an hour that GitHub answers without an account. |
| 10 | Which branch gets a pull request? | Every branch of the fork that holds something new and never had one | A pull request the owner closed is never opened again under another number. |
| 11 | How long does he keep a skill while GitHub checks a newer version of it? | Until the checks have ended, at most 24 hours | A better version must not cost him the good one, and a check that never ends must not keep an old one for good. |
| 12 | Which skills does the program protect beside those that check orders and names? | Also `walle-home-control`, `walle-morning-brief`, `walle-screen-switch`, `walle-form-fill`, `walle-matrix-login`, `walle-media-render`, `walle-comment-reply`, `walle-mastodon-login`, `walle-mastodon-reshare`, `walle-pr-watch` and `walle-model-choose` | Only their text keeps private things in the home, or says how he answers strangers, publishes, logs in and picks a model. The owner may shorten the list. |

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
- [x] It waits until each workflow named in the rules ran green for exactly this pull request: in the owner's repository, from walle's fork, on its branch and its newest commit. A green check of another app does not count, nor does a run of another branch with the same commit.
- [x] The checks run only for pull requests to `main`. One that is sent to `main` later waits for a run of its own.
- [x] It waits when GitHub does not say that it can be merged into the owner's `main`, because GitHub starts no checks for one that conflicts.
- [x] It waits for the owner when it touches anything outside `inner/skills`, `tests/skills` and `docs`.
- [x] It waits for the owner when it touches a protected skill, a test of one, or another place that belongs to one.
- [x] It waits for the owner when it changes or deletes a test they accepted, or adds a file to a folder with such tests. Only new tests in a new folder go live by themselves.
- [x] Each folder of tests runs in a process of its own, with an empty place for compiled files, and may not change the checkout, whatever the name of the file is. So a new one cannot switch off the others by mistake.
- [x] It waits for the owner when a commit names no model, or one that is not on the list.
- [x] It waits for the owner when it holds a link, a submodule, a built program that nobody can read, a file above the size limit, or a file name that git or a terminal reads as something else.
- [x] It waits for the owner when a new skill has the name of another one, a name that differs from its folder, no name that starts with `walle-`, or a head that another program could read as another name. The same holds when a skill goes away, for a page beside the skills, and for a page that programs read as orders, such as `AGENTS.md`.
- [x] What the owner closed, or merged and undid, does not come back by itself, whatever its branch is called now. A change waits for them when it brings a new skill of the same name, wherever it lies, or touches a file of the closed one, until their own `main` has changed there. One with a lower number goes on when he had exactly this commit already and it does not hold everything the closed one held; else it waits, too. The no also covers an older version he had. A new text under a new name cannot be recognised.
- [x] A missing fact ends the look and is no answer: a closed pull request that GitHub shows but does not send, or a git that was killed or ran out of time or memory. Only a clear no of git, or too much output, speaks against a pull request. When git breaks off three looks in a row at the same commit, that commit counts as unreadable for as long as that goes on, so that it holds back nothing else. The owner reads which closed ones nobody can read.
- [x] It waits for the owner when it changes more files than the rules allow.
- [x] The rules, the protected skills and the models stand in one file, read from the owner's `main` only. A pull request that changes this file changes nothing about itself.

### In the box

- [x] The job brings the owner's `main` into the fork's `main` only when nothing of the fork gets lost, and never by force.
- [x] It opens the missing pull requests with title and text from the commits and one line that an AI made them, at most five a day. When GitHub never takes one, the next has its turn; when it wants no more questions, the job stops until its next run.
- [x] It writes only to `main` and `inner-live` of the fork, never to a branch of the owner.
- [x] It calls no model, and prints nothing when all is well.
- [x] A lock that a killed git left behind goes away by itself, and a message names the reason git gives, not its advice.
- [x] The box and the Pi read the address, both repositories and both branches from one file.

### On the Pi

- [x] The box takes a commit only when the Pi computed the same one that `inner-live` holds. A changed `inner-live` changes nothing. When something in it made him ill before, the box takes the same without that. What the owner closed or merged does not wait for `inner-live`, so a box that shows nothing new cannot keep what they said no to.
- [x] Right before a switch GitHub is asked again, also for the checks of what is new, and also when a switch that was cut off is finished later. When anything moved, or a check ran again or is no longer green, the switch does not happen and the next look decides. When GitHub does not answer, nothing new comes, and a switch that was cut off only goes back. What only leaves waits for nobody but the owner.
- [x] The switch waits for a quiet moment, at most three hours, and happens at most once in six hours. The way back and `make grow-off` do not wait.
- [x] What the owner closes or undoes leaves him also when the box does not answer a question about his jobs or whether he is busy, when he is ill, when another skill needs what was closed or undone, when GitHub sends the list of pull requests but nothing else, and when the newest `main` of the owner makes him ill. Then the state is built from the last good `main`; something they undid that already lies in that one goes once he is well with a newer `main`.
- [x] A skill that is live stays in its last good version while GitHub checks newer ones or has not answered yet, at most 24 hours, and as long as the newest one made him ill or waits only for its turn. When the owner refused the same files, it leaves at once. Other changes do not wait for it.
- [x] Nothing from the fork is ever run on the Pi, and no token lies there.
- [x] A box without a clone starts, with the owner's `main`.
- [x] After a switch the Pi looks for at most fifteen minutes whether Hermes is healthy and every rule and skill he loaded is the checked one. If not, the last good commit comes back by itself.
- [x] When several things were new and he fell ill, the owner's `main` comes next, without them and then alone, and after it one half of them, then a smaller part at each switch. What he had before comes back together. One that made him ill alone while others still waited gets one more try each time another one came that it may need. When nothing else waits any more, it stays out until it changes. Meanwhile what the owner closes leaves. A `main` that made him ill alone is tried again once a day. So one bad minute costs neither, and none of them costs the one beside it.
- [x] An illness counts against a change only when he had it and is well again without it. When he is ill with the last good version, too, the message blames no change, nothing new comes until he is well, and then the change gets another try.
- [x] Without internet, or when GitHub says "too many requests", everything stays as it is.
- [x] One pull request that nobody can read holds back only itself. What GitHub or the box sends cannot fill the memory or the disk of the Pi, and the archive with his rules and skills is read up to a fixed number of entries and for a fixed time. Anything else counts as nonsense.
- [x] A green answer of GitHub is remembered for its pull request and commit for six hours, so what is live costs hardly a question, and a check that ran again and is red still counts. Only the runs of walle's own fork count.

### For the owner

- [x] `make grow-status` says what is live, what comes next, what waits and why, in plain words with links. It never shows a report from before the last `make grow-on`, and it says when a look was cut off.
- [x] `make grow-off` brings back the owner's own `main` at once, also without internet, while the sign of a deploy stands, and after a power cut in any step, with whatever that left behind. It stays off. It ends within an hour, also when the box answers nonsense or the internet swallows every question. When he is not back, it says so and why.
- [x] `make grow-on` starts it.
- [x] One message comes when something goes live and one when something waits for them. The same thing is never told twice, and what waits a second time is told again.
- [x] The page for the owner says that the model line is walle's own word and no proof, and against whom the check does not protect.

## Tests

`tests/pi/grow` keeps and breaks every rule once, with real git repositories on disk and a stand-in for the public pages of GitHub. `tests/pi/grow/journey` is the test from end to end: two containers without internet play the Pi and the box, and one skill goes the whole way. It runs on GitHub when a part of growing changes. The steps for the real Pi stand in [grow.md](../../../tests/on-pi/grow.md).

## Left out

- A proof of which model wrote a commit. That needs signed orders, which another change brings.
- Growing in walle's forks of other projects. The skill `walle-upstream-script` is for those.
- Moving the program on the Pi to a new version by itself. `make grow-on` does it, and `make grow-status` says when it is due.
