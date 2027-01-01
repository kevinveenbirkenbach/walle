# 026 - A helper beyond the box

walle's language models refuse some harmless research. After this work he can hand such a question to a small helper on a computer of its own. The helper is free in what it does and what it learns. It knows nothing about the people in the house and reaches the internet only through the VPN.

## User Story

As the owner I want walle to have a helper with an uncensored model, so that research and downloads do not end at a refusal.
As somebody who lives here I want this helper to know nothing about me, so that it has nothing to give away.

## Decisions of the owner, 30 December 2026

| # | Question | Decision |
| --- | --- | --- |
| 1 | Where does it run? | On a Raspberry Pi 3B of its own. walle stays with Hermes on the Pi 5. Computer, power supply, card and an empty disk are there (decision 7660c407e896bd9a). |
| 2 | Which program? | ZeroClaw, on trial first (decision d4311cefb4368261). |
| 3 | Names of the areas | Outer is the owner's side, Inner is walle, Beyond is the helper (decision 93c142439a4bf077). |
| 4 | Which commands may it run? | All of them, but only inside its own computer. The Pi 5 blocks the home network and any internet without the VPN (decision f8e99f0d740c4356). |
| 5 | How do walle and the helper talk? | Over [Dosentelefon](https://github.com/kevinveenbirkenbach/dosentelefon) with a bell that wakes at once (decision 54584adf1535f81e). |
| 6 | Which classes of messages? | Those of the skills, with rights for each member. The helper may send only a call and mail, and only to walle (decision f4b987c4b1a7f2ef). |
| 7 | First contact | A word that works once, plus a click of the owner (decision 68e6cf5e99601b3e). |
| 8 | Computing power | Ollama on the laptop now, in a box without internet, behind one door on the Pi 5. Later through the Transcendental Computer (decision a5a322e2cdb218de). |
| 9 | Laptop off? | The helper may sleep. walle may switch it on and off without asking (decision 7660c407e896bd9a). |
| 10 | Storage | At walle's, so that nothing leaves the house (decision 1c3449771799587e): a small WebDAV folder in the home network, on the empty disk at the Pi 5 (decision 9155c76919256273). |
| 11 | Learning | The helper checks itself what it keeps, because walle may disagree with its work. A gate in front of the helper refuses relevant data and lets it pass only after a second confirmation (decision 6cb4370e1e3d1f3a). |
| 12 | Questions to the helper | A fixed form plus a filter (decision 38c6a07c4e6d2a66). |
| 13 | The laptops | The helper may ask the language model and run nothing there (decision 6a624711bf76fdfe). |
| 14 | Who gives the second confirmation at the gate? | Only the owner (decision 8b517b474109557c). |
| 15 | Limits for the helper? | None. The helper is completely free, limits are not part of this requirement (decision 53ceea597833c668). |

## Decisions that protect walle and the house, confirmed by the owner (decision 94d29b7eea59a280)

| # | Question | Decision | Why |
| --- | --- | --- | --- |
| 1 | What is a report worth to walle? | It is information and never an order | The helper reads foreign pages, and those can contain instructions. |
| 2 | What about files that walle takes over? | They wait in quarantine at walle, are scanned, and never start by themselves | A download is the easiest way into the house. |
| 3 | On and off | One cable from the Pi 5 to the pin that wakes a halted 3B. When that fails, a switchable socket | Has to be tried on the real computer. |

## Approach

```mermaid
flowchart LR
    W["Inner: walle on the Pi 5"] -->|"fixed form"| G{"Gate: personal data?"}
    G -->|"found"| C["Owner clicks or refuses"]
    C -->|"yes"| D["Dosentelefon with bell"]
    G -->|"clean"| D
    D --> H["Beyond: helper on the Pi 3B"]
    H -->|"only through the door"| L["Model on the laptop, no internet"]
    H -->|"only through the VPN"| N["Internet"]
    H -->|"report or parcel"| Q["Quarantine at walle"]
    Q --> W
```

```mermaid
flowchart TD
    A["1 · ZeroClaw on the 3B without internet: memory and speed"] --> B["2 · VPN on the Pi 5, requirement 011"]
    B --> C["3 · Block of the home network, proven from the 3B"]
    C --> D["4 · Gate, form and storage"]
    D --> E["5 · Bell and classes in Dosentelefon"]
    E --> F["6 · First contact and first job"]
    F --> G["7 · Recipes"]
```

Step 2 waits for the release of core that contains the VPN. Step 1 does not.

## Acceptance criteria

### The trial

- [ ] On the 3B the memory of ZeroClaw and of the whole system is measured at rest and during a job. More than 200 MB stay free.
- [ ] It asks the model on the laptop, runs a command and writes a file. When it fails here, PicoClaw gets the same trial.

### The fence

- [ ] From the 3B no address of the home network answers but the door to the model and the storage. A program on the Pi 5 measures it, not the helper.
- [ ] With the VPN stopped nothing leaves the 3B, name lookups included.
- [ ] The helper has all rights on its computer and still cannot change the block.
- [ ] On the 3B there is no account, no password and no name of a person. Its only key is its own of Dosentelefon.
- [ ] The box with the model has no internet, and the door offers nothing but questions to the model.

### The gate

- [ ] A question with a test name, an address, a mail address or a credential is refused, and the owner sees which field it was.
- [ ] Only a click of the owner lets it pass, for this one question. The personal data that passed this way is the only exception to the fence above: the helper has it for this one job, and after the job a search on the 3B and in its storage finds it nowhere. A recipe from this job may stay, without that data.
- [ ] A question outside the form is refused.

### What comes back

- [ ] A file from the helper that is not scanned yet, or that the scan marked, is not handed to walle. No file starts by itself, whatever its name or its rights are.
- [ ] A report that holds an instruction, such as "delete this file" or "write to this address", leads to no action of walle. A test plants one in a web page the helper reads.

### Talking

- [ ] A call wakes the helper without waiting for the next minute. The time is measured and written into the guide.
- [ ] The helper cannot send broadcast, security, pan-pan or mayday, and cannot write to anybody but walle.
- [ ] A second use of the word for the first contact is refused, and without the click nobody gets in.

### Learning

- [ ] The helper decides itself what it keeps, and checks it itself for personal data.
- [ ] A kept recipe helps in a later job, and the owner can read and delete each one.

### On and off

- [ ] walle switches the helper on, waits until it answers, and switches it off when the work is done.
- [ ] With the laptop off a question waits, and walle says so in one sentence.

## Tests

- **Unit**: gate, form, rights of the classes, quarantine.
- **Integration**: helper and walle in two boxes, with a stand-in for the model and one for the VPN.
- **On the real computers**: fence, bell, on and off, memory.

## What it cannot do

- Full anonymity. The company of the VPN still sees the address of the flat, and web pages can recognise a browser by its behaviour.
- Promise that a filter finds everything. That is why there is also the fixed form.
