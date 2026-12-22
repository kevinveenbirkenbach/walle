# 010 Backup

walle remembers what a household told him for months, and all of it lies on one disk beside a warm computer. After this work a copy is made every night, a second one lies in another place, and once a month a copy is really brought back to life to prove that it works. When a copy fails, the owner hears it the next morning and not on the day he needs it.

Status: draft. The numbers of the comparison and the results of the done check follow.

## Decisions

Every decision is a proposal until the owner merges it.

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | Who makes the copy? | The Pi, from outside the box | walle is root in his box. A copy he can reach is no copy. |
| 2 | How are databases consistent? | One read-only btrfs snapshot of the whole box | All files are frozen at the same moment. PostgreSQL and SQLite recover from it as after a power cut. |
| 3 | What is a good copy? | A copy whose bytes were all read back and carry the mark `good` | A run that was cut off never sets the mark. |
| 4 | Which copies stay? | 7 daily, 4 weekly, 6 monthly, counted over good copies only | The newest good copy stays whatever the numbers say. |
| 5 | How does the second place get its copies? | The Pi sends them with a key that can only add | The server gets no door into the flat, and it works behind a home router. |
| 6 | Who deletes in the second place? | The server itself, one folder per month | It needs no key for that, and the Pi has no say. |
| 7 | How is a deletion matched? | By the time of the consent, to the second | It is one of the two dates SOUL.md allows, and it names the folder of the person. |
| 8 | Where does the news come from? | The Pi itself, not walle | An alarm must not depend on the thing it watches. |

## Acceptance criteria

- [ ] Copy, change, restore: checksums and database rows are the same as before.
- [ ] A changed byte, a full disk, a killed run and a second run at the same time are each found and leave the good copies alone.
- [ ] Root in the box cannot read, change or delete a copy. The key of the Pi cannot delete a copy in the second place.
- [ ] `make backup-test` passes a good copy, fails a copy without database with a clear sentence, and sends no packet.
- [ ] A person deleted after the copy is still gone after the restore.
