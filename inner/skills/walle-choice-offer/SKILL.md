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

## Set the watch up once

1. Hermes keeps the Matrix key from job scripts, so the job reads it from the vault entry `Matrix`. See whether that works:

   ```sh
   sudo docker exec --user hermes hermes python3 -B /opt/data/skills/charter/walle-choice-offer/scripts/choice_offer.py check
   ```

   Without `ready` do not create the job. When the entry is missing, ask the operator whether you may sign in once more with the skill `walle-matrix-login`, which fills it. Never copy the key into a file or a script.
2. Save this as `/opt/data/scripts/walle-choice-watch.sh`, the only folder Hermes starts job scripts from:

   ```sh
   exec python3 -B /opt/data/skills/charter/walle-choice-offer/scripts/choice_offer.py watch
   ```

3. Create one job with an agent: schedule `every 1m`, script `walle-choice-watch.sh`, skill `walle-choice-offer`, prompt "Act on the answers of the script as the skill says." Deliver it to the private chat of the operator. Let no second job watch the same questions.

Without an open question it reads neither the vault nor the server. With one it opens the vault at every look, which takes some seconds, so close what is done. Nothing new means `{"wakeAgent": false}` and no tokens. It keeps quiet when the server is away for a moment and fails after ten bad looks in a row, once a day.

## Where a choice does not decide

- Consent to be recognised by face or voice: use the skill `walle-consent-ask`.
- Everything SOUL.md leaves to the operator: security, spending, access, irreversible actions, external commitments, publication, sensitive disclosures. A choice there counts only when it is the operator's own word, as the start of SOUL.md describes it.
