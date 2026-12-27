# walle's own money

walle can have a small wallet of his own. People give him a few euros, and he pays for what helps the household. He starts with **play money**, which is worth nothing. Real money comes after two weeks of practice.

You type every command on your own computer, in the folder of this repository. walle must be [set up](setup.md) already, with a [password database of his own](extras.md#9-optional-hand-the-agent-your-keepass-database).

| Word | Means |
| --- | --- |
| Words | 12 to 24 plain words. Whoever has them has the money. |
| Sealed copy | a file with these words that only your key can open |
| Address | the number that people send money to |

## What is safer

| Kind | For what | How safe |
| --- | --- | --- |
| Bitcoin, the **normal wallet** | money that stays | **Safer.** The words alone bring everything back. |
| Lightning | small payments at once | **Only for small amounts, like the cash in your pocket.** The money depends on the other side, and it needs one more file to come back. |
| Handshake (HNS) | another coin with its own words | Like the normal wallet. Fewer programs know it. |

## From nothing to the first play money

walle needs the [VPN](../household/vpn.md) or Tor for this. Without one of them he asks no server and says so.

1. Install the program that opens the sealed copy: `sudo apt install age`.
2. Make your key: `age-keygen | age -p > ~/walle-wallet.key.age`. It asks twice for a password for the key. The screen also shows one line with `Public key:` and a text that starts with `age1`.
3. Copy the file `~/walle-wallet.key.age` onto a USB stick and put it in a safe place outside your home. Write the password on paper and keep it in **another** place. **Nobody can make this key or this password again.** Never send them to walle or to anybody.
4. Copy the lines that start with `WALLET_` from `inventory/config.env.example` to the end of `config.env`. Fill in three of them:

   | Line | What you write |
   | --- | --- |
   | `WALLET_OWNER_KEY` | the text that starts with `age1` |
   | `WALLET_OWNERS` | your account in the chat with walle, such as `matrix:@name:example.org` |
   | `WALLET_CHAT` | the chat where he tells you about money. Ask him: "What is the address of this chat for hermes send?" |

5. Type `make wallet-test`. It takes up to half an hour the first time. The last line must say `OK: the sealed copies`.
6. Open the first sealed copy:

   ```bash
   age -d -i ~/walle-wallet.key.age ~/walle-wallet/walle-wallet-practice-bitcoin-words.age
   ```

   It asks for the password of your key. You see the coin, the network and the words.
7. Build the wallet from these words on your computer, to see that they work. Get Electrum from its [official page](https://electrum.org) and check its signature as that page says. Start it with `--signet` behind the name of its file, such as `./electrum-4.8.4-x86_64.AppImage --signet`. Choose *Standard wallet*, then *I already have a seed*, type the words and choose a password. In the menu *View* choose *Show Addresses*. Copy the **first** address of the list.
8. Tell walle this address: `make wallet-opened COIN=bitcoin ADDRESS=<the first address>`. The answer must say `The wallet for bitcoin is open`.
9. Ask walle in your chat: "Show me an address for a gift in Bitcoin." He answers with an address that starts with `tb1`.
10. Search the web for "signet faucet". Such a page gives away play coins. Give it the address of step 9. Wait half an hour and ask walle: "Look into your wallet." He writes: `A donation arrived`. Without your question he looks three times a day.

The page `walle-wallet-practice.html` in the folder `~/walle-wallet` lists everything that came and went. `make wallet-copies` brings the newest one. An older sealed copy is never lost: it stays there with a number behind its name.

The wallet on your computer has the same words as walle's. So close it after step 7 and delete it in the menu *File*. Two open wallets with the same words disturb each other.

## The two weeks of practice

Each line has to work once, for Bitcoin and for Handshake. Handshake has its own words: do steps 6 to 8 again with the file `walle-wallet-practice-handshake-words.age` and `COIN=handshake`. Build that wallet with [Bob Wallet](https://bobwallet.io) on the network *regtest*. This way was not tried here yet. `make wallet-real` needs these steps too, also when you want Bitcoin only.

| What | How |
| --- | --- |
| Receive | Bitcoin: step 9 and 10. Handshake: ask walle for an address and type `make wallet-gift ADDRESS=<his address>`. |
| Pay | Order it in your chat, with a purpose, an amount and an address. For Bitcoin make a play wallet of your own: start Electrum as in step 7, but choose *Create a new seed*. Take an address of that one. For Handshake take the one that `make wallet-gift` named last. |
| Wrong address | Order a payment with one letter changed in the address. walle must refuse. |
| Too little money | Order more than there is. walle must refuse. |
| No way out | Switch the VPN off, wait five minutes and ask walle to look into his wallet. He must say that he asks no server. |
| Recovery | step 8 |
| Lightning | Ask walle to open a channel, to pay and to take something. Then do the recovery in `tests/on-pi/wallet.md`. |

`make wallet-real` names what is missing. It changes nothing before the two weeks are over and every line has worked.

## Real money

1. Type `make wallet-real`. It makes **new** words for real money. The words of the play money stay what they are.
2. Do steps 6 to 8 again, with the file `walle-wallet-real-bitcoin-words.age` and Electrum without `--signet`. Delete this wallet from your computer afterwards: its words are real money now.
3. Copy the folder `~/walle-wallet` onto the USB stick with your key. After each new Lightning channel type `make wallet-copies` and copy the folder again. walle writes you a line when he opens one.
4. Send a small amount first and let walle pay it back to you.

**Give walle only as much as you can lose.** He rules over his own computer. So whoever takes over that computer can also take the words, and with them all the money. The daily limit stops a stranger who talks walle into payments. It does not stop somebody who has the words.

These lines of `config.env` are for real money. The first three may say `none` for a start, the others need a value.

| Line | What it does |
| --- | --- |
| `WALLET_TOR` | a Tor proxy the box can reach. While it runs, every question goes through Tor. When it does not run, the VPN alone has to do. |
| `WALLET_BITCOIN_SERVER` | your own Electrum server. Without it walle asks one of the list Electrum brings along. |
| `WALLET_HANDSHAKE_NODE` | a Handshake node that serves light wallets. Without it there is no wallet for real Handshake money. |
| `WALLET_LIGHTNING_MOST` | the most that may lie in Lightning, in BTC. The smallest channel has 0.002. |
| `WALLET_BITCOIN_A_DAY` | the most that may leave in 24 hours over Bitcoin and Lightning together, in BTC |
| `WALLET_HANDSHAKE_A_DAY` | the same for Handshake, in HNS |
| `WALLET_COPIES` | the folder on your computer for the sealed copies |

Donations belong to you, so ask somebody who knows whether you have to name them to the tax office. This page is no legal or tax advice.

## walle is gone: from the sealed copy to the money

You need the USB stick with your key and with the folder `walle-wallet`, the paper with its password, and any computer. You need neither walle nor the Pi.

1. Is walle still running somewhere? Switch him off. Two wallets with the same words disturb each other.
2. Install `age`: on Debian and Ubuntu with `sudo apt install age`, elsewhere from its [official page](https://age-encryption.org).
3. Open the sealed copy, with the names of your files:

   ```bash
   age -d -i walle-wallet.key.age walle-wallet-real-bitcoin-words.age
   ```

   It asks for the password of your key.

4. Get Electrum from its [official page](https://electrum.org), check its signature as that page says, and start it.
5. Choose *Standard wallet*, *I already have a seed*, and type the words. Choose a password.
6. Wait until the dot at the bottom right is green. The money of the normal wallet is there. Without Lightning go on with step 10.
7. For each file `walle-wallet-real-channel-….age`: open it like in step 3 and copy the long text behind `Backup:`.
8. In Electrum open the tab *Channels*, choose *Import channel backup* in its menu and paste the text.
9. Click the channel with the right mouse button, choose *Close* and then *Request force-close*. The other side closes the channel. **Wait up to two weeks** and open Electrum once a day. The money comes into the normal wallet by itself.
10. Send everything to a new wallet of your own. After that nobody needs the old words any more.

For Handshake do steps 1 to 3 with the file `walle-wallet-real-handshake-words.age`. Then install [Bob Wallet](https://bobwallet.io), choose *Import* and type the words.

## When something does not work

| You see | Do this |
| --- | --- |
| `Neither the VPN nor Tor of the household runs` | Look after the VPN: `make status` |
| `That is not the first address of this wallet` | Did you start Electrum with `--signet`? Is it the first line of the list? |
| walle shows no address | Step 8 is missing. |
| You lost your key or its password, or somebody else has them | Make a new one with steps 1 to 4 and type `make wallet-test`, with real money `make wallet-real`. walle locks new copies. Do steps 6 to 8 again: until then he shows no address and pays nothing. Did somebody else have the key **and** a copy? Then the words are no secret any more: move the money to a new wallet. |
| `The vault has lost the words` | Bring the money home with the sealed copy, as described above. To begin anew, move the old file `walle-wallet-…-words.age` out of `/srv/walle-shared` in the box and delete the entry `Wallet/…-opened` in walle's vault. |
| walle says that he does not know whether a payment went out | Tell him to send **the same number** again. It pays at most once. |
| `walle asks the other side to close the channel` | Nothing to do. The box was an old copy or a run was cut off. The money comes home into the normal wallet. |
