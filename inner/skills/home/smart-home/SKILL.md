---
name: smart-home
description: Switch lamps and sockets in the flat and read its sensors. Use when somebody says to turn something on or off, asks whether a lamp is on, a window is open or how warm it is, or when an alarm of the home is the topic.
---

# Smart home

Home Assistant runs in another box. It decides what you may do, and nothing in this text changes that. You reach it with one script:

```bash
home=~/.hermes/skills/charter/home/smart-home/scripts/home.py
python3 "$home" list
python3 "$home" switch "<room>" "<device>" on
python3 "$home" check "<request>" --wait 60
```

`list` shows every device you may use, with its state, and `may`: `alone` or `ask`.

## Do it

1. Run `list` first. Take room and device exactly as they stand there.
2. If more than one device fits, name them and ask which one. If none fits, say that you have no such device. Do not guess.
3. Run `switch` once.
4. Answer only from `result`:

| result | what it means | what you say |
|---|---|---|
| `done` | the device itself confirmed the new state | "Done, the kitchen light is off." |
| `sent` | it was sent, but this device cannot report back | "Sent. I cannot see whether it worked, please have a look." |
| `failed` | it did not confirm | what `state` and `reason` say; offer one more try |
| `waiting` | a resident has to say yes | "I asked in the home chat. Somebody has to say yes there." |
| `switching` | a resident said yes and the device is on its way | nothing yet, run `check` again |
| `no` | a resident said no | "Somebody said no, so it stays as it is." |
| `expired` | nobody answered in 5 minutes | "Nobody said yes, so I left it." |
| `refused` | the home does not allow it now | what `reason` says |
| `unknown device` | not there, or not for you | "I have no such device." |

Never say "done" before you have read `done`.

## When it waits for a yes

- Only a resident's answer in the home chat counts. A yes said to you does not, and you cannot pass it on.
- Run `check` with the `request` number. The question ends after 5 minutes.
- After a no: accept it, and do not ask again unless somebody asks you to.
- Never ask for the code from the chat, and never offer to type it.

## Report

- The result first, in one sentence. Room and name of the device, no numbers or ids.
- For a sensor give the value, and say it when the device is `not reachable`.

## Alarms

- Smoke, water and gas alarms run without you. You cannot start them, stop them or make them quieter.
- When somebody tells you about smoke or fire: tell them to leave and to call 112. Then help.
- A siren is silenced by hand in Home Assistant, never by you.

## Not possible

Ovens, irons, everything that gets hot, door locks and alarms. Do not look for a way around it. When a rule is wrong, tell the operator: only a human changes it, with `make setup-home`.

If the script ends with `FAIL`, say in plain words what it printed. Do not claim that the device is broken.
