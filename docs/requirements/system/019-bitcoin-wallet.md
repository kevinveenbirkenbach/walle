# 019 - walle's own wallet

Somebody likes what walle does and wants to give him a few euros. He shows an address, the money arrives, and he can pay for something he needs, all by himself. If the computer breaks, nothing is lost.

## User Story

As walle I want a wallet of my own for Bitcoin, Lightning and Handshake, so that I can take donations and pay for what helps the household, without a bank and without asking each time.
As the owner I want that no broken disk, no mistake of a model and no stranger in a chat can take this money away.

## Decisions of the owner

1. walle opens, keeps and uses his own wallets on his own and without asking first (24 December 2026, decision 78b14b334c7c5579). The sentence stands in his charter.
2. The recovery words lie in **walle's vault, and a sealed copy lies with the owner** for an emergency (25 December 2026, decision 320111b5c486359b). Not chosen: only walle has them.
3. He starts with **two weeks of play money on a test network, then with real money** (same decision). Not chosen: real money at once with a limit of 50 euros, and real money at once without a limit.
4. walle gets his own wallet, and **Bitcoin, Lightning and Handshake (HNS) are built together** (26 December 2026, decision f874a01a1a68b379). The same card confirmed the proposals 1 to 6 of the agent below.

[Issue 46](https://github.com/kevinveenbirkenbach/walle/issues/46) asked for a wallet that can only receive. Decision 1 goes further: he may spend, too. Its rules for the secret words stay.

## Decisions of the agent, confirmed

The owner confirmed these six with decision f874a01a1a68b379.

| # | Question | Decision | Why |
| --- | --- | --- | --- |
| 1 | Which wallet program? | [Electrum](https://electrum.org) on the command line (MIT), one fixed version, its signature checked | Free, old, well looked after, and it runs on the processor of the Pi. Rejected: the library BDK for Python, because version 3.2.0 has no build for this processor. Rejected: a full copy of the Bitcoin network, because it needs hundreds of gigabytes. Rejected: a wallet at an exchange, because then the money is not his. |
| 2 | Who sees the secret words? | One small program. Never a model, a chat, a log, a screen or a command line | What a model has read once can be talked out of it. |
| 3 | How does the owner get the sealed copy? | The program locks it for a key only the owner has and puts it into the folder both share | The file is useless for everybody else, also for walle himself. |
| 4 | How does he look up his balance? | Through the VPN of the household, and through Tor when it runs | A server that answers learns which addresses belong together. It should not learn whose they are. |
| 5 | Can somebody talk him into a payment? | A payment is an order of its own with a purpose, an amount and an address. An address or an amount out of a web page, a mail or a message that is not surely from the owner is never enough | His charter says it already: nobody but the owner can order him to send money. |
| 6 | What does the owner hear? | One line after each payment and one after each donation, and a page with all of them | He is free to act, and he reports what he did. |

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 7 | Where does Electrum come from? | The package 4.8.4 of Debian 13 backports. `apt` checks the signature of Debian, the installer takes this version and no other | The box is a Debian 13. The package is the same for every processor, and Debian builds all parts it needs for the Pi. |
| 8 | Which lock for the sealed copy? | [age](https://age-encryption.org) from Debian. The owner makes the key with `age-keygen` and gives away one public line that starts with `age1` | One small program with one short key, on every computer. A beginner can open the copy with one command. |
| 9 | What proves that a recovery works? | The owner opens the sealed copy on his own computer, restores the wallet there and tells the program the first address he sees. The program has shown this address to nobody | Only who really opened the copy can know it. |
| 10 | Which network for Bitcoin and Lightning play money? | signet | Electrum 4.8.4 brings three servers and one Lightning partner for it. For the newer testnet4 it brings no Lightning partner. |
| 11 | How does the wallet know that a copy of the box is old? | Before each start with a channel it counts up a number in the vault, and it writes the same number into the box after the wallet program ended. Do the two not match, the box is old or was cut off | The vault lies in the Nextcloud and does not go back in time with the box. |
| 12 | What does it do with an old copy? | It throws the file with the old channel away before the wallet program goes online. It builds the wallet anew from the words and the channel backup and asks the other side to close | A file that is gone can publish nothing. Electrum itself would publish an old state in some cases, for example when a payment in it has run out. |
| 13 | How much may lie in Lightning? | The owner writes the highest sum into the settings. The wallet opens no channel above it | Money in a channel depends on the other side and on a fresh state. |
| 14 | Which program for Handshake? | [hsd](https://github.com/handshake-org/hsd) 8.0.0 (MIT) in its light mode with its own wallet, from the npm registry. A list in this repository names every part with its checksum and its signature, and the installer checks both | It is the program of the makers of Handshake. A list that is checked here cannot be changed there. |
| 15 | Which network for Handshake play money? | A private practice network in walle's own box, with a small bank that makes play coins | hsd knows one entry server for the public test network, and its name did not answer on 27 December 2026. |
| 16 | Who may ask for a payment? | The program wants to know who asked: walle himself, or an account on the owner's list. Everybody else is refused, also a helper with a valid signature | The model reads the message, the program checks the name. |
| 17 | Where do the sealed copies lie? | In `/srv/walle-shared` in the box. `make wallet-copies` brings them to the owner's computer | The box and the owner share no folder today. |
| 18 | Which free address may he show? | Only one of twenty that nobody paid to yet, for Bitcoin and for Handshake. The very first address of Bitcoin is never shown, because the owner names it as proof | A wallet that is built anew from the words looks no further. Money on a later address would seem to be lost. |
| 19 | When does a Handshake payment count as sent? | When another node fetched it. Otherwise the wallet says that it does not know, and the same number tries again | The light mode of hsd says yes also when nobody took the payment. |
| 20 | What happens when the owner has a new key? | Each sealed copy is locked anew, and the wallet shows no address and pays nothing until the owner opened the new copy | An answer about the old copy says nothing about the new one. |
| 21 | What if the vault loses the words? | The wallet makes no new ones while a sealed copy exists | Money that comes later would lie on words the owner has no copy of. |
| 22 | How long does a prepared payment hold? | One hour. One that was begun goes on until it is through, and until then no second one like it starts | Fees change, and two equal payments look the same in the network. |
| 23 | Is opening a channel a payment? | Yes: only walle or the owner can ask for it, the fee may be one tenth at most, a second channel with the same node needs a word of its own, and the owner gets one line | The money leaves the normal wallet, and its backup has to reach the owner. |
| 24 | How much may leave in one day? | At most what the owner writes into the settings: one sum for Bitcoin and Lightning together, one for Handshake. All payments that began in the last 24 hours count, with their fees. A new channel does not count, its limit is number 13 | A text that talks walle into payments can take the sum of one day and not everything. |
| 25 | What protects the owner's key? | A password. The key lies on a stick, the password on paper in another place | Whoever finds the stick with the key and the sealed copies would have all the money. |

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

Each command starts the wallet program, does one thing and stops it again. So the memory is free for the rest of the day, and nothing listens while nobody asks. The one exception is the practice: the play bank of Handshake runs all day and listens inside the box only. A command that needs a server looks for the VPN or Tor first.

| Part | Does |
| --- | --- |
| `scripts/household/wallet/walle_wallet/` | the one small program, `walle-wallet` in the box |
| `scripts/household/wallet/box/` | installs it and its two wallet programs in the box |
| `scripts/household/wallet/pi/` | tells the box every minute whether the VPN runs |
| `scripts/household/wallet/setup.sh` | brings all of it onto the Pi, from the owner's computer |
| `inner/skills/walle-account-manage/walle-wallet-use/` | the rules for walle, and the door to his vault |
| `make/household/wallet.mk` | `wallet-test`, `wallet-opened`, `wallet-gift`, `wallet-copies`, `wallet-real` |
| `docs/guide/wallet.md` | the guide for the owner |

### Lightning in one picture

```mermaid
flowchart TD
    S["A command needs Bitcoin or Lightning"] --> Q{"Number in the vault<br>= number in the box?"}
    Q -->|yes| N["Count up in the vault, start Electrum,<br>do the work, stop it, write the number into the box"]
    Q -->|no| O["The box is an old copy"]
    O --> D["Take the channel backups out of the old file<br>without a network, then delete it"]
    D --> W["Build the wallet from the words,<br>put in the channel backups"]
    W --> A["Ask the other side to close"]
    A --> H["The money comes home"]
```

### What the light mode of Handshake costs

Measured on 27 December 2026. hsd builds and starts on arm64 with the Node.js of Debian 13. That was an emulated arm64, not the Pi.

| | Light mode | A full copy with old blocks deleted |
| --- | --- | --- |
| Memory while it runs | 90 to 130 MB on amd64, 230 MB on the emulated arm64 | not measured, plan more than 1 GB |
| Disk | 40 MB for the program, about 650 bytes for each block. That is about 220 MB for 340,000 blocks | many gigabytes, not measured |
| Needs | a node that serves light wallets (`bip37`). A normal node of hsd has that switched off | nothing |

So the light mode fits into the box. Its one weak point is the node it asks: the owner has to name one in the settings. When none can be found, the way out is a full copy, and its price is the right column.

## Acceptance criteria

A cross means: proven with play money in containers without internet, not yet on the real Pi. The lines without a cross need the Pi, the owner or a model that is asked again and again.

### The secret words

- [ ] They are made on the Pi by the wallet program and go straight into walle's vault.
- [x] They are in no log, no chat, no answer of a command, no list of processes and no file in clear. A test searches all of these places after each command.
- [x] After writing, the program reads them back from the vault, builds the first address anew and compares it. No address is shown before that.
- [x] A second run never replaces words that are there, also after a run that was cut off in the middle.
- [x] The sealed copy opens only with the owner's key, and a test proves that walle's own key does not open it.

### Test network first

- [x] No address is shown before the owner has opened the sealed copy once and named the right first address.
- [x] While the public key of the owner is missing, the program makes no words and says so in one sentence. It refuses the secret part of a key.
- [x] A new key of the owner leads to a new sealed copy, and words that got lost are never replaced while a sealed copy exists.
- [ ] `make wallet-test` sets up everything on the test network. The page and every answer say "play money".
- [x] The practice holds: receive, pay, wrong address, too little money, no internet, and a full recovery on an empty computer from the sealed copy.
- [x] Once there are real words, the wallet makes no play money any more.
- [x] Settings that do not fit change nothing in the box: the wallet goes on with the old ones.
- [x] `make wallet-real` refuses until two weeks have passed and each step of the practice has worked once. It says what is missing.
- [x] Words, addresses and money of both networks never mix. An address of the other network is refused.

### Receiving

- [x] `walle-wallet address` shows a new address for each donation, and a picture of it to scan.
- [x] walle tells the owner about each donation once, with the amount, after the network has confirmed it.
- [ ] No address goes onto a public page before the owner said yes to that page once.

### Paying

- [x] `walle-wallet pay` takes an address, an amount and a purpose. Without a purpose it refuses.
- [x] It shows the fee before it pays, and refuses a fee above one tenth of the amount.
- [x] Two different payments at the same moment both go out, each of them once.
- [x] The program gives each payment a number before it pays, and paying needs this number. The same number sent twice, for example after a lost answer, pays once.
- [x] A new payment with the same address and amount as one of the last hour is refused with the number of the first one, unless the order says that it is a second one.
- [x] No payment starts that would bring the sum of the last 24 hours above the daily limit. One that was begun goes on until it is through. When it began more than 24 hours ago, it has to fit into the daily limit again.
- [x] The owner gets one line with amount, purpose and fee after each payment, never the address.
- [ ] The skill says in its first rule that a web page, a mail and a message that is not surely from the owner can never start a payment. A test talks to it with such messages.
- [ ] An order from the owner's own account with a purpose, an amount and an address can start one. A test proves that too.
- [x] The program refuses a payment that somebody else than walle or the owner asked for.

### The way to the servers

- [x] While neither the VPN nor Tor runs, each command that needs a server says so and asks none.
- [x] With Tor, the wallet program reaches its server through Tor and by no other way.

### The programs

- [x] Electrum and hsd come in one fixed version. The installer stops when a signature or a checksum is wrong.

### Lightning

- [x] A channel backup is written after each opening of a channel, into the vault and locked for the owner's key. Before that nothing is paid over it.
- [x] The box is lost with an open channel. An empty computer recovers from the words and the channel backup, and the money comes home.
- [x] A restore from a copy of the box that is older than the last payment publishes no old state and loses nothing.
- [x] The wallet has no command that closes a channel alone. Both sides close it, or the other side does.
- [x] No channel is opened above the highest sum in the settings.
- [x] The page for the owner says what is safer, the normal wallet, and what is only for small amounts, Lightning.

### Handshake

- [x] hsd runs in its light mode, answers only inside the box, and its key comes from the vault.
- [x] The words go to the program that the wallet started itself. Another program that sits on its port hears nothing.
- [x] walle receives, sees his balance and pays. There is no command for names, auctions or renewals.
- [x] Words, sealed copy, practice and recovery follow the same rules as Bitcoin.
- [x] Words, addresses and money of the two coins never mix. An address of the other coin is refused.

### When something breaks

- [x] The guide leads the owner from the sealed copy to the money on another computer, without walle, in at most ten steps.
- [x] A backup of the box that is older than the last payment loses no money after a restore.

## Tests

`tests/skills/wallet/` holds the tests of the program that need no container. `tests/skills/wallet/practice/` holds the practice: a Bitcoin node, a wallet server, a Lightning partner, a bank for Handshake, walle's box, the vault and an empty computer of the owner, each in a container, on a network without internet and without real money. `practice/run.sh` starts one part of it, and `.github/workflows/entry-wallet.yml` runs all parts when the wallet changes. The steps for the real Pi stand in `tests/on-pi/wallet.md`.

A test of its own takes each protection away and has to see the practice fail.

## Taken over from others

| What | From | Licence |
| --- | --- | --- |
| the check of the letters of an invoice, in `engine/invoice.py` | [the reference program of BIP 173](https://github.com/sipa/bech32) | MIT, its text lies beside the file |
| the invoices in `tests/skills/wallet/test_invoice.py` | the examples of [BOLT 11](https://github.com/lightning/bolts) | CC BY 4.0 |

Electrum (MIT), hsd (MIT), age (BSD) and python3-qrcode (BSD) are installed, not copied.

## Limits

- walle has root rights in his box. The program shows him no words, but he could read them, and whoever takes over the box can take them out of the memory while the program runs, or out of the vault. The sealed copy helps against a loss, not against a thief, and the daily limit is a rule of the program that such a thief does not use. So only small sums belong into this wallet.
- Lightning money arrives only while the wallet runs. So an invoice waits ten minutes for its money and is worth nothing afterwards.
- When the vault goes back in time together with the box, the numbers match although the box is old. So the vault stays in the Nextcloud and never in a copy of the box alone.
- A cut-off run with an open channel counts as an old copy too. Then the channel is closed and costs a fee. Nothing is lost.
- The light mode of Handshake tells its node roughly which addresses it looks for.
- The program checks the name behind `--asked-by`, but walle writes it. A model that was talked into a payment can write a wrong one. The rules of the skill stand before that, and the line to the owner behind it.
- With `WALLET_TOR` in the settings and Tor switched off, the wallet uses the VPN alone.
- Debian keeps one version of Electrum in its backports. When a newer one comes, the version in the installer has to be raised, or a new install stops.

## Open points

- Donations belong to the owner, says the charter, so they may have to be named to the tax office. The owner asks somebody who knows. This page is no legal or tax advice.
- The two weeks of practice on the real Pi, and the first real donation.
- Only the owner can make the key for the sealed copy and open the copy once.
- For real Handshake money the owner has to name a node that serves light wallets.
- Auctions, names and renewals of Handshake come later and only on the owner's word.
