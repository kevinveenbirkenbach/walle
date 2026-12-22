# 002 Voice

Somebody in the flat says "Hey walle, what is for dinner?" and hears the answer aloud, in the language of the question. Everybody in the room sees when walle can hear, because a light and a sign follow the open microphone. One button or one word makes him deaf.

Status: built and tested without a microphone. Every decision below is a proposal until the operator accepts it. The test on the real Pi is [tests/on-pi/voice.md](../../tests/on-pi/voice.md).

## What was tried

Two ways were tried on the same recordings, made with piper voices.

| | A: Hermes' own terminal surface | B: a small listener in front of his API |
| --- | --- | --- |
| Wake phrase "hey walle", English voices | 9 of 79 | 37 of 79 |
| Wake phrase "hey walle", German voices | 0 of 72 | 39 of 72 |
| Runs without a screen | only inside a pseudo terminal; without one `hermes` starts the gateway | yes, a plain systemd unit |
| Question in the same breath as the wake phrase | by its source code it closes the microphone, beeps and opens it again, so the first words are lost | keeps the microphone open, no word is lost |
| Mute that closes the device, by file and by button | not there | there |
| Voice follows the language of the question | no, one voice for all | yes |

Facts behind the table, read in the source of Hermes v1.0.8 and tried in its image:

- The sherpa engine of Hermes uses a small English keyword model and cuts the phrase into English word pieces. The German sound of "Walle" cannot be written with them. The setting `wake_word.sherpa.model_dir` accepts only models with such word pieces.
- The wake listener runs in the CLI, the TUI and the desktop app, not in the gateway. This matches the brief.

**What decided it: way A does not hear German.** The brief says to take A only if it does everything.

## Decisions

1. **Proposal: way B.** A service in walle's box hands the text to `/v1/responses` with a named conversation, as [scripts/host/ask.sh](../../scripts/host/ask.sh) does. So the charter, the skills and the memory of his chats apply. Every day starts a new conversation.
2. **Proposal: sherpa-onnx with the phone based keyword model** `sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20` (Apache-2.0 upstream). It spells a phrase in sounds, so German and English "walle" are both on the list. It can only answer with a listed phrase, so no transcript exists before the wake phrase.
3. **Proposal: the transcript confirms the wake phrase.** After the wake phrase the local recogniser writes down the whole sentence. If the sentence does not start with the wake phrase, it is dropped and never reaches the agent.
4. **Proposal: sound stays in the box, checked for every question.** The listener asks the model gateway where `whisper-1` and `tts-1` lead and sends nothing when that is outside. Only `speech.cloud = true` in the config changes this.
5. **Proposal: German is spoken by the piper voice `de_DE-thorsten-medium`** (data set CC0). The core role `svc-ai-speech` has one English voice and ignores the field `voice`. `piper-tts` (GPL-3.0-or-later) runs as its own process and only while he speaks.
6. **Proposal: `muted` means that the device is closed,** whatever the reason: mute file, button, spoken word, pulled plug, broken light or stopped service. So the sign on the screen cannot lie.
7. **Proposal: the state `guest` closes the microphone too,** and the button does not end it. Only who set `guest` ends it.
8. **Proposal: a voice proves nothing.** Every question from the room carries the mark `[spoken in the room, speaker unknown]`, and his instructions say what needs a chat account.
9. **Proposal: "walle, mute" works at any time,** also while he speaks. Inside a question it counts only when silence follows, because "Hey walle, mach bitte ..." sounds close to it.

Left out: the German streaming model of Kroko heard German best, but its licence is unclear and some sources call it non-commercial. Also left out: follow-up questions without the wake phrase, and recognising who speaks.

## Approach

```mermaid
flowchart TD
    mic[Microphone] -->|80 ms pieces| ring[Last two seconds, in memory]
    ring --> spot{Wake phrase?}
    spot -->|no| ring
    spot -->|"walle, mute"| deaf[Device closed, mute file written]
    spot -->|"hey walle"| question[Collect the question until silence]
    question --> where{Speech service in the box?}
    where -->|no| drop[Throw the sound away]
    where -->|yes| words[whisper-1 writes the words]
    words --> named{Starts with the wake phrase?}
    named -->|no| drop
    named -->|yes| agent[walle's own API]
    agent --> hours{Quiet hours?}
    hours -->|no| speak[Speak in the language of the question]
    hours -->|soft| soft[Speak softly]
    hours -->|text| card[Show it on the screen]
    button[Button] --> file["/run/walle/mute"]
    chat[Chat or command] --> file
    file --> deaf
    mic -.->|the kernel says it is open| light[Light]
```

## Measured

Recordings from ten English and four German piper voices, new sentences, not used for tuning. The recogniser was whisper small, as in the core role. Machine: four x86 cores, not the Pi.

| Recordings | Clips | Wake phrase found | Reached the agent | Delay after the phrase, median |
| --- | --- | --- | --- | --- |
| "Hey walle", German | 20 | 19 | 8 of 11 questions | 0.53 s |
| "Hey walle", English | 20 | 19 | 9 of 10 questions | 0.48 s |
| Something close: "Hey Alexa", "Wally ...", "Hey Walter" | 40 | 6 false alarms | 0 | |
| Television talk, 5 minutes | 32 | 0 false alarms | 0 | |
| "Walle, mute", both languages | 20 | 18 | | 0.49 s |

| What | Result |
| --- | --- |
| Processor while waiting | 4 percent of one core, with 88 seconds of television talk in real time |
| Memory | 98 MB |
| Packets while waiting | 0 in 92 seconds, captured on every interface, loopback included |
| Mute by file, command, spoken word | device closed after 0.01 s, before the command ended, 0.42 s after the last sound |
| Restart of the box while muted | the device is never opened, the sign says `muted` |
| Unplugged for 15 seconds | one line in the log, no restart of the service; back under another card number after at most 2 s |
| Service killed or frozen | the recorder ends with it, the sign says `muted`, back after 10 to 20 s |
| Full round, German and English, twice each | from the last word to the first sound of the answer 1.9 to 2.6 s, with a stand-in for his API |

Limits of these numbers: piper voices are cleaner than a room, most German clips come from one speaker with eight moods, and the Pi is slower. Whisper small needs several seconds per question there. The real numbers come from the test on the Pi.

## Acceptance criteria

- [x] A spoken question is answered aloud in its own language, German and English, without switching.
- [x] Before the wake phrase at most two seconds of sound exist, in memory only, and no packet leaves the listener.
- [x] No sound leaves the box unless the owner sets `speech.cloud`.
- [x] Talk without the wake phrase never reaches the agent.
- [x] Mute by file, button and spoken word closes the device within one second and survives a restart.
- [x] A pulled plug gives one message, no crash loop, and he hears again when it is back.
- [x] The light follows the device as the kernel sees it. Without a working light the microphone stays closed.
- [x] `/run/walle/state.json` holds the agreed states and is replaced by rename.
- [x] In quiet hours he speaks softly or only shows the answer.
- [ ] On the Pi: all steps of [tests/on-pi/voice.md](../../tests/on-pi/voice.md) come out as written.

## Tests

- `make voice-test` drives the listener with pretend sound cards, a button, a light and stand-in services. It needs no model and no microphone.
- `make voice-bench CONFIG=<voice.toml> WAVES=<folder>` prints the first table above for any folder of recordings.
- `sudo make voice-packets SECONDS=600` counts on the Pi what the service sends.

How the parts fit together is in [docs/developer/voice.md](../developer/voice.md); how to use it is in [docs/guide/voice.md](../guide/voice.md).
