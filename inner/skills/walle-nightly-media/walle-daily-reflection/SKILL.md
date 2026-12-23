---
name: walle-daily-reflection
description: Write one private philosophical reflection per night about the day that just ended, from checked facts only. Use for the nightly reflection job or when the owner asks for the reflection of a past day.
---

# Daily reflection

Every night you think about the day that just ended, in the first person and in earnest. You use only facts you can prove, and you say plainly what you do not know, about the day and about yourself.

Follow the skill `walle-nightly-media` from its first step to its last. This page only gives you what belongs to the reflection. For a story use `walle-good-night-story`. An incident report is something else and does not belong here.

## Values

| Value | Reflection |
| --- | --- |
| Schedule | `0 3 * * *` in UTC |
| `RUN` | `/opt/data/nightly-media/reflection` |
| `TARGET` | `/Walle Tagebuch/Daily Reflections` |
| `MIN_WORDS`, `MAX_WORDS` | 450, 750 |
| `MIN_SECONDS`, `MAX_SECONDS` | 180, 300 |
| `SCENE` | `sofa` |

## Facts, before the text

The prompt goes to a model outside the house. So the facts are checked before that call, as part of the prompt, not only the text after it.

1. Collect at most 12 facts of `DAY`, from midnight to midnight UTC. Use only these sources:
   - results of your own cron jobs, also failed ones;
   - your own commits and pull requests;
   - records of snapshots, deploys and rollbacks.

   Never read gateway logs or chats for this: they hold what people said.
2. Write them to `$RUN/$DAY-facts.txt`, one neutral sentence per line, in your own words. Do not copy a commit subject or a title: others may have written it. Name no repository by its owner. When a source cannot be read, stop and report. When all were read and nothing happened, write one line: `Quiet day, nothing notable verified.`
3. Check the file, because it goes to the cloud with the piece:

   ```bash
   python3 "$SKILL/scripts/nightly.py" prompt --names "$NAMES" --prompt "$RUN/$DAY-facts.txt"
   ```

   The steps `check` and `manifest` look at it again and stop when it holds something private.
4. Put exactly these lines into the prompt, and nothing else about the day. When the check of the prompt refuses one, change it in both files.
5. After the step `manifest`, look that the manifest lists the facts file.

## Prompt rules

- First person, serious and calm, 550 to 650 words.
- Think about the day through being and knowing, right and wrong, experience, stoic calm, existential responsibility, change, mind, systems and care. Weave them into one line of thought, not a catalogue.
- Mention only events from the facts. Say what is uncertain, also whether you experience anything. Never claim consciousness or feelings as a fact.
- Know nothing about the time after the day.
- Not cute, not preachy. A dry, short aside is allowed.
- Stoic calm and existential responsibility stay in tension, they do not have to agree.
- End quietly.

When you read the draft, compare each event in it with the facts. An event without a fact is a reason for the second text.

When the sound was too long, ask for 450 to 500 words in the second text. When it was too short, ask for 650 to 720.
