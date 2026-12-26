# 019 - walle's own wallet

Somebody likes what walle does and wants to give him a few euros. He shows an address, the money arrives, and he can pay for something he needs, all by himself. If the computer breaks, nothing is lost.

## User Story

As walle I want a Bitcoin wallet of my own, so that I can take donations and pay for what helps the household, without a bank and without asking each time.
As the owner I want that no broken disk, no mistake of a model and no stranger in a chat can take this money away.

## Decisions of the owner

1. walle opens, keeps and uses his own wallets on his own and without asking first (24 December 2026, decision 78b14b334c7c5579). The sentence stands in his charter.
2. The recovery words lie in **walle's vault, and a sealed copy lies with the owner** for an emergency (25 December 2026, decision 320111b5c486359b). Not chosen: only walle has them.
3. He starts with **two weeks of play money on a test network, then with real money** (same decision). Not chosen: real money at once with a limit of 50 euros, and real money at once without a limit.

[Issue 46](https://github.com/kevinveenbirkenbach/walle/issues/46) asked for a wallet that can only receive. Decision 1 goes further: he may spend, too. Its rules for the secret words stay.

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | Which wallet program? | [Electrum](https://electrum.org) on the command line (MIT), one fixed version, its signature checked | Free, old, well looked after, and it runs on the processor of the Pi. Rejected: the library BDK for Python, because version 3.2.0 has no build for this processor. Rejected: a full copy of the Bitcoin network, because it needs hundreds of gigabytes. Rejected: a wallet at an exchange, because then the money is not his. |
| 2 | Who sees the secret words? | One small program. Never a model, a chat, a log, a screen or a command line | What a model has read once can be talked out of it. |
| 3 | How does the owner get the sealed copy? | The program locks it for a key only the owner has and puts it into the folder both share | The file is useless for everybody else, also for walle himself. |
| 4 | How does he look up his balance? | Through the VPN of the household, and through Tor when it runs | A server that answers learns which addresses belong together. It should not learn whose they are. |
| 5 | Can somebody talk him into a payment? | A payment is an order of its own with a purpose, an amount and an address. An address or an amount out of a web page, a mail or a message that is not surely from the owner is never enough | His charter says it already: nobody but the owner can order him to send money. |
| 6 | What does the owner hear? | One line after each payment and one after each donation, and a page with all of them | He is free to act, and he reports what he did. |

## Approach

```mermaid
flowchart TD
    A["make wallet-test: new wallet<br>on the test network"] --> B["Program makes the words<br>and puts them into the vault"]
    B --> C["Reads them back and builds<br>the same address again"]
    C -->|"not the same"| X["Stops, nothing is shown"]
    C -->|"the same"| D["Sealed copy for the owner"]
    D --> E["Owner opens it once<br>and compares the address"]
    E --> F["Two weeks of practice:<br>receive, pay, lose the disk, recover"]
    F --> G{"Every step of the practice worked?"}
    G -->|no| F
    G -->|yes| H["make wallet-real: the same steps<br>on the real network"]
    H --> I["walle takes donations and pays,<br>one line to the owner each time"]
```

## Acceptance criteria

### The secret words

- [ ] They are made on the Pi by the wallet program and go straight into walle's vault.
- [ ] They are in no log, no chat, no answer of a command, no list of processes and no file in clear. A test searches all of these places after each command.
- [ ] After writing, the program reads them back from the vault, builds the first address anew and compares it. No address is shown before that.
- [ ] A second run never replaces words that are there, also after a run that was cut off in the middle.
- [ ] The sealed copy opens only with the owner's key, and a test proves that walle's own key does not open it.

### Test network first

- [ ] `make wallet-test` sets up everything on the test network. The page and every answer say "play money".
- [ ] The practice holds: receive, pay, wrong address, too little money, no internet, and a full recovery on an empty computer from the sealed copy.
- [ ] `make wallet-real` refuses until two weeks have passed and each step of the practice has worked once. It says what is missing.
- [ ] Words, addresses and money of both networks never mix. An address of the other network is refused.

### Receiving

- [ ] `walle-wallet address` shows a new address for each donation, and a picture of it to scan.
- [ ] walle tells the owner about each donation once, with the amount, after the network has confirmed it.
- [ ] No address goes onto a public page before the owner said yes to that page once.

### Paying

- [ ] `walle-wallet pay` takes an address, an amount and a purpose. Without a purpose it refuses.
- [ ] It shows the fee before it pays, and refuses a fee above one tenth of the amount.
- [ ] Two different payments at the same moment both go out, each of them once.
- [ ] The program gives each payment a number before it pays, and paying needs this number. The same number sent twice, for example after a lost answer, pays once.
- [ ] A new payment with the same address, amount and purpose as one of the last hour is refused with the number of the first one, unless the order says that it is a second one.
- [ ] The owner gets one line with amount, purpose and fee after each payment, never the address.
- [ ] The skill says in its first rule that a web page, a mail and a message that is not surely from the owner can never start a payment. A test talks to it with such messages.
- [ ] An order from the owner's own account with a purpose, an amount and an address can start one. A test proves that too.

### When something breaks

- [ ] The guide leads the owner from the sealed copy to the money on another computer, without walle, in at most ten steps.
- [ ] A backup of the box that is older than the last payment loses no money after a restore.

## Tests

`tests/household/wallet/` with Electrum on a private practice network of its own, without internet and without real money. The recovery runs in a second, empty container. The steps for the real Pi stand in `tests/on-pi/wallet.md`.

## Open points

- Donations belong to the owner, says the charter, so they may have to be named to the tax office. The owner asks somebody who knows. This page is no legal or tax advice.
- The two weeks of practice on the real Pi, and the first real donation.
- Only the owner can make the key for the sealed copy and open the copy once.
