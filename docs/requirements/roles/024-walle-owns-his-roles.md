# 024 - walle owns his roles, and a copy lies at home

The building blocks that only walle needs move into walle's own GitHub account. Everything he owns there is copied to the Git server of his owner by itself. When GitHub is gone one day, nothing is lost and walle can still be set up.

## User Story

As the owner I want the things of walle to belong to walle, so that Infinito.Nexus holds only what everybody needs.
As the owner I want a copy of each of his repositories on my own server, and a check that turns red when one is missing, so that I do not have to trust that he thought of it.
As walle I want to improve my skills on my own, but not to decide about the limits that hold me.

## Decisions of the owner, 27 December 2026

| # | Question | Decision |
| --- | --- | --- |
| 1 | Where do walle's roles live? | In walle's GitHub account (decision db53133ce20fa423). This replaces "the original lives at Infinito.Nexus" of [014](014-walle-in-roles.md). |
| 2 | What does not move? | The backup of the box, the health watcher `web-app-pulse`, the guard of the lamps, the invented AI for tests, and `svc-ai-robot` in core (decision 8ffaca35d9fd348c). |
| 3 | How do his repositories get to the Git server? | The Git server fetches them itself. A skill makes walle set this up whenever he makes a repository, and a health check fails when he did not (decision 4c0b399dee418f85). |
| 4 | Where do settings and secrets live? | In two private repositories on the Git server: one for the inside of the box, one for the Pi around it (decision 5e8a76136f6d0fe2). |
| 5 | What comes first? | The backup, then the VPN, then the rest (decision f7575cf851ecc43a). |

## Who owns what

What guards walle does not belong to walle.

| Role | Owner | Today |
| --- | --- | --- |
| `web-app-noticeboard`, `svc-ai-task-log`, `web-app-home-fixture` | walle | repository at Infinito.Nexus, moves |
| `dsk-screen`, `svc-ai-voice`, `dsk-games`, `dsk-room-fixture`, `svc-storage-disk-fixture` | walle | built, no repository yet, starts at walle |
| `web-app-cozmo`, `web-app-cozmo-fixture` | walle | not a role yet, starts at walle |
| `web-app-skills` | open, see below | not a role yet |
| `svc-bkp-box-2-device`, `web-app-pulse`, `svc-ai-home-guard` | Infinito.Nexus | built, no repository yet |
| `svc-ai-model-fixture` | Infinito.Nexus | repository there, stays |
| `svc-ai-robot`, `web-app-hermes`, `svc-virt-incus`, `svc-net-wireguard` | core | stay |

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | What are his roles for core? | The tier "community" of core's requirement 142: a public repository with the topic `infinito-nexus-role`. An inventory names address, release and commit | Core knows this already. No role of walle has to be accepted by core. |
| 2 | Can a change of walle reach the Pi by itself? | No. An inventory names one exact commit. Who may change that line stands in [014](014-walle-in-roles.md#who-lets-a-new-version-run-at-home) and stays | His account could be taken over. Then nothing changes at home. |
| 3 | How does a repository move? | The owner transfers it on GitHub, walle accepts. He must not have a fork or a repository of that name before | GitHub keeps issues, history and releases, and old addresses lead to the new place. |
| 4 | How is the copy made? | As a mirror of the Git server that fetches several times a day | For public repositories it needs no key of GitHub, and walle cannot forget to upload. |
| 5 | Which repositories? | All public ones in his account, forks included, and this one. An exception stands in one list with its reason | A list of what is copied would be forgotten. A list of what is not copied is read. |
| 6 | Who checks? | A small program without AI, once a day, in walle's box. It asks both servers itself | walle's word is no proof. |
| 7 | And when somebody rewrites or deletes on GitHub? | The mirror follows, so the check remembers the last commits and turns red when one is gone from the history. The nightly backup of the Git server has the old state | A mirror alone is not a backup. |
| 8 | What is secret in the two private repositories? | Every secret value is encrypted with Ansible Vault. The two vault passwords are different, long and made by a generator. The one of the box lies in walle's KeePass, the one of the Pi only with the owner | Who gets the repository still has no secret. |
| 9 | May a secret come to GitHub, encrypted? | Never | What was public once stays public. |

## Approach

```mermaid
flowchart LR
    subgraph gh["GitHub, public"]
        r["walle's roles"]
    end
    subgraph git["Git server of the owner"]
        m["mirror of each role"]
        i["private: inside of the box<br>walle writes"]
        o["private: the Pi around it<br>only the owner writes"]
    end
    r -- "fetched several times a day" --> m
    c["daily check, no AI"] -. "compares" .-> r
    c -. "compares" .-> m
    c -- "red" --> owner["the owner hears it"]
    r -- "one exact commit" --> box["walle's box"]
    m -. "when GitHub is gone" .-> box
    i --> box
    o --> pi["the Pi"]
    box -- "asks for a change" --> o
```

### The skill

`walle-repository-publish` holds the whole way of a new repository: licence, README, first commit, public only after the owner's yes, mirror on the Git server, one run of the check. A repository counts as published only when the check is green.

### The check

`make check-copies` prints one line per repository and ends with an error when one is red.

| It finds | Answer |
| --- | --- |
| Same branches, tags and commits on both | green |
| No copy | red |
| The copy is older than one day | red |
| A commit of yesterday is gone from the history | red, and the last good commit is named |
| A repository is gone from GitHub | red, the copy stays |
| One server does not answer | "unknown"; red after one day |

walle's daily look at himself runs it. Red reaches the owner once, and again after a week when nothing changed.

### When GitHub is gone

1. The owner turns the mirror into a normal repository, one click on the Git server.
2. The inventory names the address of the Git server instead of GitHub. The commit stays the same, so nobody can slip in something else.
3. walle works there until GitHub is back.

## Order

1. **Backup:** the copy of the box runs on the real Pi, and one copy was really started again ([010](../system/010-backup.md)).
2. **VPN:** core gets its small change, then `make setup-vpn` and `make vpn-check` ([011](../system/011-vpn.md)).
3. **Account:** walle has an account on the Git server with two-factor login.
4. **Copies:** skill and check, first for what he owns today.
5. **Move:** the three repositories, then the roles that start at walle. The games console is the first of those.
6. **Settings:** the two private repositories. walle deploys from inside his box for the first time.

## Acceptance criteria

### Roles

- [ ] Each role of the table lies where the table says, and the old address leads to the new place.
- [ ] Each role of walle deploys on GitHub from its new place, without a file of Infinito.Nexus that names the old one.
- [ ] An inventory with the new address and the same commit gives the same files at home as before.
- [ ] A new commit in walle's account changes nothing at home until the line in the inventory is changed.

### Copies

- [ ] A new public repository of walle has a copy on the Git server within one day, without anybody doing it by hand.
- [ ] `make check-copies` is red for each red line of the table above, shown by a test with two invented servers.
- [ ] A repository on the list of exceptions is printed with its reason.
- [ ] The check needs no key of GitHub, and no key stands in its output.
- [ ] One role was deployed from its copy while GitHub was out of reach.

### Settings and secrets

- [ ] Both repositories are private. A visitor without login and a second account see neither of them.
- [ ] walle can write into the one of the box and not into the one of the Pi. There he can only ask for a change.
- [ ] A commit with a secret in plain text is refused before it is made, and the refusal does not print it.
- [ ] The history of both begins with the first encrypted state. Nothing older is taken over.
- [ ] No file of either repository lies on GitHub. The check looks for it.
- [ ] The box can be set up from the repository of the box and the password in the KeePass alone, shown once in a second box.
- [ ] walle deployed one change from inside his box, and went back one version.

## Tests

`tests/skills/care/repository/` with two invented servers for the check; `tests/check/` for the commit that is refused; `tests/on-pi/` for the first deploy from inside and for the day without GitHub.

## Open points

- Who owns `web-app-skills`, the role that puts his hub on his computer? Proposal: walle, because the program itself stays in the skills collection.
- Does walle have an account on the Git server? He tells it only with the owner's yes.
- Where does the owner keep the password of the box for the day when the cloud with walle's KeePass is gone too?
