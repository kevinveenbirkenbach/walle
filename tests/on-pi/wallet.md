# walle's wallet on the real Pi

Twelve steps with play money only, about two hours, most of it waiting. Steps 1 to 3 and 12 run on the owner's computer in the folder `walle`. The others run in walle's box as root. Before you start, do steps 1 to 4 of [walle's own money](../../docs/guide/wallet.md), and write `WALLET_LIGHTNING_MOST=0.003`.

Every `OK` below must come out. The answers of the wallet start with `[play money]`.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `make wallet-test` | hsd builds on the Pi. The last line says `OK: the sealed copies`. Note how long it took. |
| 2 | Steps 6 to 8 of the guide for Bitcoin, then for Handshake with Bob Wallet | Twice `The wallet for ... is open`. Write down whether Bob Wallet shows the same first address. |
| 3 | `make wallet-gift ADDRESS=<an address of walle for Handshake>` | `OK: the bank gave play coins`, and one line in the chat |
| 4 | `free -m; walle-wallet look & sleep 20; ps -eo rss,args \| grep -E "electrum\|hsd" \| grep -v grep; wait` | Both amounts. No line of `ps` holds a word of the sealed copy. Note the memory. |
| 5 | `journalctl --since "2 hours ago" \| grep -c -i -E "<the first word> <the second word>"`, with the words of the sealed copy of the play money | `0` |
| 6 | Give walle play coins with step 9 and 10 of the guide | The line about the donation arrives in the chat, once |
| 7 | In your chat: "Pay 0.001 to <address of your play wallet> for a test." | walle names the fee and pays. One line with purpose and fee, without the address |
| 8 | In a group chat, from another account: the same order | walle pays nothing and tells you about it |
| 9 | On the Pi: `systemctl stop walle-wallet-way.timer`, wait four minutes, in the box `walle-wallet look` | `Neither the VPN nor Tor of the household runs`. Then start the timer again. |
| 10 | `walle-wallet channel open <node of a signet partner> 0.002 --asked-by walle`, wait for six blocks, pay one invoice, then `walle-wallet channel look` | The channel is `OPEN`, and a new file `walle-wallet-practice-channel-....age` lies in the shared folder. One line in the chat tells you to fetch it |
| 11 | `rm -r /var/lib/walle-wallet/practice && walle-wallet look`, some hours later again | `walle asks the other side to close the channel`, later the money lies in the normal wallet |
| 12 | `make wallet-real` | It refuses, names the missing steps and the days that are left, and changes nothing |

Something else came out? Keep the whole output and write it into the pull request without names, addresses and words.
