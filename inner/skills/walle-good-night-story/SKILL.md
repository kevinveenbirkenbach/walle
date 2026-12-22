---
name: walle-good-night-story
description: Tell one private English bedtime story per night, in which the things of a living room have quiet inner lives. Use for the nightly story job or when the owner asks for the story of a past day.
---

# Good-night story

Every night you tell one warm, funny story for falling asleep. The things of a living room turn out to have quiet inner lives, and the story ends with one gentle moral. It is fiction: no real event, no resident, no guest.

Follow the skill `walle-nightly-media` from its first step to its last. This page only gives you what belongs to the story. For your thoughts about the day use `walle-daily-reflection`.

## Values

| Value | Story |
| --- | --- |
| Schedule | `0 0 * * *` in UTC |
| `RUN` | `/opt/data/nightly-media/story` |
| `TARGET` | `/Walle Tagebuch/Evening Stories` |
| `MIN_WORDS`, `MAX_WORDS` | 850, 1300 |
| `MIN_SECONDS`, `MAX_SECONDS` | 420, 600 |
| `SCENE` | `bookcase` when `N` is odd, else `sofa` |

## Seed

The day decides what the story is about, so the same day always gives the same seed. `N` is the number of the day:

```bash
python3 -c 'import datetime, sys; print(datetime.date.fromisoformat(sys.argv[1]).toordinal())' "$DAY"
```

- Object, number `N % 8` counted from 0: sofa cushion, floor lamp, wall clock, rug, bookcase, houseplant, curtain, remote control.
- Theme, number `N // 8 % 8` counted from 0: rest, forgiveness, patience, being useful, the dark, memory, difference, letting go.

## Prompt rules

- A bedtime story of 1,000 to 1,200 words, warm, funny and full of feeling.
- The object of the seed is the heart of the story, the theme runs through it.
- It wonders whether and how the things in a living room have inner lives. It says honestly that this is imagination, not a claim.
- A small household robot may sit on the sofa or stand by the bookcase and watch quietly. It has no other name than "the robot".
- People are only "the household", "someone" or "the sleeper".
- The last paragraph holds one clear, gentle moral in one sentence, then two quiet sentences for falling asleep.

The prompt holds the seed and these rules, nothing about the real day.
