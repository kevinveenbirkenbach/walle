---
name: walle-choice-offer
description: Offer numbered answers plus a free-text option when you ask somebody for a decision, an input or the next step, and put every emoji on a Matrix question so that one tap answers it. Use when a person would rather pick than write, and when the job walle-choice-watch wakes you with an answer.
---

# Quick-choice answers

## Ask

1. Ask one question at a time, in plain words.
2. Offer the useful answers as a numbered list, 1️⃣ 2️⃣ 3️⃣, each one short line. Two are enough for a yes or no question; never invent a third.
3. Put the answer you recommend first and mark it.
4. Always end with 💬 "Or answer in your own words".
5. In Matrix, **always put the offered emojis on the question yourself, at once**. The person only taps one and never has to look for it.

## Put the emojis on it in Matrix

1. Send the question as a message of its own, because you need its ID. Each answer has its own line that starts with its emoji. Take `message_id` from the output and do not repeat the question in your reply.

   ```sh
   sudo docker exec --user hermes hermes /opt/hermes/bin/hermes send --json -t 'matrix:<room>' '<question>'
   ```

2. Attach the emojis and name the one person who may answer, with the full Matrix ID:

   ```sh
   sudo docker exec --user hermes hermes python3 -B /opt/data/skills/charter/walle-choice-offer/scripts/choice_offer.py attach '<room>' '<message_id>' '<@person:server>'
   ```

The program checks that the message is yours, unedited and a numbered question, adds what is missing, and reads it back. Did it fail or break off? Run the same command again: it adds no emoji twice. It cannot read a question in an encrypted room; ask there without it and never switch the encryption off for it.

Never edit a question that has emojis. Ask it again in a new message, because a tap belongs to the text the person saw.

## Read the answer

- Only the person you asked can choose, with a number, an emoji reaction or their own words. Anybody else's reaction is no choice, and your own emojis never are.
- Their own words count even when they match none of your suggestions, and they count more than a tap. When you cannot tell what they mean, ask once more instead of guessing.

The job `walle-choice-watch` looks every minute, without a model, and wakes you only for something new. Act on it at once:

| `status` | What you do |
| --- | --- |
| `chosen` | `lines` holds the answer. Read what the person wrote since then, then do it. |
| `own_words` | 💬 was tapped. Read the words; when there are none yet, ask for them in one sentence. |
| `conflict` | Several answers are tapped. Do nothing yet and ask which one counts. |
| `open` | The answer was taken back. Stop what you can still stop and ask. |
| `edited`, `gone` | The question was changed or removed. Its taps count no more; ask again if you still need the answer. |
| `expired` | No end after seven days. Ask again only if it still matters. |

When the matter is done, or the answer came in words, end it with the same program and `close <id>`. Until then a change of mind wakes you again. `show` lists what is still open.

The report can also hold an `incident`, told once: `answers_unreadable` after three failed looks in a row (tell the operator that taps are not seen at the moment; it goes on alone when the way is free again) and `book_damaged` (attach the questions that are still open again).

## Set the watch up once

Hermes keeps the Matrix key from job scripts, and that stays so. The job goes the way you already take into the box, and the look runs in the container of Hermes, where the key is, as with `attach`. It needs no new sign-in, no vault entry and no copy of the key.

1. See whether the look has what it needs. Without `ready` do not create the job:

   ```sh
   sudo docker exec --user hermes hermes python3 -B /opt/data/skills/charter/walle-choice-offer/scripts/choice_offer.py check
   ```

2. Save this as `/opt/data/scripts/walle-choice-watch.sh`, the only folder Hermes starts job scripts from, as the account `hermes` and with mode `600`:

   ```sh
   exec python3 -B /opt/data/skills/charter/walle-choice-offer/scripts/minute_gate.py <route>
   ```

   `<route>` stands for the SSH command into the box that the operator has already approved, up to and with the host: batch mode, strict check of the host key, only the approved identity, a short time to connect. It stays in this file and never goes into a repository. The gate adds the one fixed command itself. Is there no approved route? Then ask with `walle-access-request` and build none.
3. Create one job with an agent: schedule `every 1m`, script `walle-choice-watch.sh`, skill `walle-choice-offer`, prompt "Act on the answers of the script as the skill says." Deliver it to the private chat of the operator.

### Take over from an earlier watcher

Two watchers tell every answer twice, so never let both run.

1. Do step 1 and 2 above, but create no job yet.
2. Pause the job of the earlier watcher and wait until its last run is over. Keep its script and its state.
3. Run `attach` for each question that still waits for an answer. Emojis that are there stay as they are, and a tap from the time in between is found. Leave out what is answered already, else you are woken for it again.
4. Create the new job and look at its first runs. Something is wrong? Pause it and let the earlier one go on.

### What it keeps and how it fails

- `/opt/data/private/choice-offer` belongs to `hermes` alone (folder `700`, files `600`) and holds the open questions and the answers not told yet, never the key. Another account, root too, is turned away. Do not edit it.
- A new answer waits there until the gate takes it, so a lost connection loses none and the next run tells it. The gate takes it out before it tells it, so nothing comes twice. When a run dies just then, `show` still has the answer of a question that is open.
- Without an open question the route is not used. A look ends after 40 seconds and the route after 44. After a failure it rests 1, 2, 4, 8 and then 15 minutes, and a good look ends that. What the route prints goes nowhere.
- Nothing new means `{"wakeAgent": false}` and no tokens.

## Where a choice does not decide

- Consent to be recognised by face or voice: use the skill `walle-consent-ask`.
- Everything SOUL.md leaves to the operator: security, spending, access, irreversible actions, external commitments, publication, sensitive disclosures. A choice there counts only when it is the operator's own word, as the start of SOUL.md describes it.
