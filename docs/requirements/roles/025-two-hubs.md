# 025 - Two hubs that write each other letters

The owner has a hub on his laptop: one page with questions to click, tasks and agents. After this work walle has one too, on his own computer, and the two know each other. A question of walle can be answered on either page.

## User Story

As the owner I want to open walle's hub with the same login as his chat page, so that I can work with him from every device.
As the owner I want to see walle and his helpers in the hub on my laptop, clearly marked as visitors, so that I know who does what.
As walle I want my questions to reach the owner wherever they click, and to know for sure that the answer is theirs.

## Decisions of the owner, 27 December 2026

| # | Question | Decision |
| --- | --- | --- |
| 1 | One hub or two? | Two. walle's hub is a page of its own beside the one on the laptop, behind OAuth2 with the same account as the page of Hermes (decision 58d1db9c0c1380a6). |
| 2 | How do they talk? | Signed letters over [Dosentelefon](https://github.com/kevinveenbirkenbach/dosentelefon). Agents of another hub are easy to recognise, and their remote agents and subagents are visible too (decision 9b164e29d01de2a8). |
| 3 | What may cross? | Questions, tasks, signs of life and messages between agents from the start. Files and the comparison of skills are off and can be switched on. Everything is set in the hub under "Rules", in a way that is easy to use (decision b9de4c07467fbbe9). |
| 4 | Which hub does walle load? | The same program in its profile `light` ([014](014-walle-in-roles.md#6-web-app-skills-the-skills-hub)). |
| 5 | Who has which right? | Four fixed roles and switches: watcher, guest, coworker, owner. Each agent of another hub has exactly one role, the switches say what a role may do (decision 90406d07216aa831). |
| 6 | What does a hub see of the other one? | Name and state of each agent. Everything else only after the partner, the hub it belongs to, released it (decision 3caa04f1f9bc6443). |

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | And the helpers of an agent? | They inherit the role of their agent and never get more. The letter names the agent, and the agent names the helper | A helper has no key of its own, so a hub can only trust the agent that speaks for it. |
| 2 | Who decides about a letter? | The hub that receives it, by its own rules. What the other hub claims about rights counts for nothing | A hub that was taken over must not open the other one. |
| 3 | Where does the identity come from? | For agents from the signed list of Dosentelefon, for people from the groups of the login | Both exist already. A third list would contradict them one day. |
| 4 | What does the login alone allow? | Reading and writing. A yes that starts something needs the passkey too | walle is root in his box and could act as a page that is logged in. He cannot make a signature of the passkey. |
| 5 | What does a yes in walle's hub open? | Only things inside his box. Everything around it, money and accounts are answered on the laptop | The limit around walle must not hang on a page inside it. |
| 6 | How is more released? | The hub that wants to see more asks with a letter, for one thing such as the titles of the tasks of one agent. The owner of the asked hub says yes with the passkey, for a time or until taken back, and can take it back with one click | Tasks name customers, plans and open security holes, and walle talks to guests. So nothing opens by itself. |
| 7 | What never crosses? | Credentials, contents of files, security findings. The sending hub looks for credentials before it signs | What was sent cannot be taken back. |
| 8 | How does a letter travel? | Through a shared folder of the cloud. No hub opens a port for the other | Whoever is in walle's box must not get a way to the laptop. |

## What each role may do

| | Watcher | Guest | Coworker | Owner |
| --- | --- | --- | --- | --- |
| Sends and sees signs of life | on | on | on | on |
| Asks questions | never | on | on | on |
| Writes to agents | never | on | on | on |
| Receives tasks | never | never | on | on |
| Points to a file | never | never | off | on |
| Compares skills | never | never | off | on |
| Says yes, with the passkey | never | never | never | on |

"On" and "off" are the start and can be switched. "Never" cannot. The owner is always a person. walle starts as a coworker.

## Approach

```mermaid
flowchart LR
    person["The owner"] -- "localhost, passkey" --> a["Hub on the laptop"]
    person -- "OAuth2, passkey for a yes" --> b["walle's hub, light"]
    a -- "signed and sealed letter" --> f["Shared folder in the cloud"]
    b -- "signed and sealed letter" --> f
    f --> ra{"Rules of the laptop"}
    f --> rb{"Rules of walle"}
    ra -- "allowed" --> a
    rb -- "allowed" --> b
    ra -. "refused, with the reason" .-> a
    rb -. "refused, with the reason" .-> b
```

### One question, two pages

1. walle asks. His hub shows the card and sends it as a letter of the kind `question`.
2. The laptop shows the same card with the mark of the visitor.
3. The owner clicks on one of the two. The answer carries the signature of the passkey over exactly this question and this answer.
4. The other hub checks the signature itself, shows the answer and closes its card.
5. When both pages are clicked before the letter arrives, the first signature by time counts, and the second page says so.

### What the owner sees

- **Agents:** visitors stand in a group of their own with a badge, the name of their hub, their role and whether their last letter was checked. Their helpers hang below them.
- **Rules, page "Connections":** the table above as switches, one line per visitor to choose the role, a preview "this is what walle sees", and a list of what was released to whom, each with a button to take it back. An exception for a single agent is coloured. Each change is signed once.
- **Letters:** what waits, what was refused and why, and since when the other hub is silent.

## What the hub needs for it

The hub belongs to the [skills](https://github.com/kevinveenbirkenbach/skills) collection. These parts are built there and work for any two hubs:

- a switch for each part, so that `light` is possible;
- an address other than `localhost`, with a login in front of it and a passkey for that name;
- a door for letters: hand one in, take one out, both without knowing Dosentelefon;
- visitors in the view of agents, and the page "Connections".

walle's repository holds only the role that puts it on his computer.

## Order

1. Dosentelefon is checked and has its first release.
2. The hub gets its door for letters and its switches.
3. walle's hub starts in his box and shows only his own cards.
4. Signs of life, then questions, then tasks, then messages. Each is a pull request of its own.

## Acceptance criteria

### walle's hub

- [ ] It opens with the login of the page of Hermes. Without login it shows nothing, not even names.
- [ ] A person without the group of the owner cannot open it.
- [ ] A yes without the passkey is refused, also with a valid login.
- [ ] It stays below 512 MB, measured for a day on the Pi.

### Letters

- [ ] A question of walle appears on the laptop within two minutes and closes on both pages after one click.
- [ ] While one hub is off, the letters wait. After it is back, each arrives once.
- [ ] A changed, a repeated and an expired letter, and one of an unknown sender, are refused, and the page names the reason.
- [ ] A letter that holds a credential is not sent, and the owner sees which one it was without its text.

### Rights

- [ ] A test tries every cell of the table and gets exactly this answer, on both hubs.
- [ ] A helper cannot do more than its agent, whatever the letter says.
- [ ] A hub that calls itself owner in its letters gets no more rights.
- [ ] A change of a rule without the owner's signature has no effect.
- [ ] Without a release walle's hub shows no title and no text of an agent of the laptop. A test looks for an invented title in everything that was sent.
- [ ] A release shows exactly the one thing it names, and nothing more one minute after it was taken back.

### Easy to use

- [ ] Somebody who has never seen the page gives a new visitor a role in one minute, without help.
- [ ] Each switch says in one sentence what happens when it is on.
- [ ] The page works on a phone and with the keyboard alone.

## Tests

In the skills collection: two hubs in one test, joined by a plain folder as carrier, with the table of rights as input. In this repository: the role is deployed on GitHub with a login in front of it. On the Pi: one question from walle to the laptop and back.

## Open points

- The passkey for the second address has to be registered once, on each device.
- With more than two hubs each pair has its own folder. That is fine for a handful and has to be looked at again beyond it.
