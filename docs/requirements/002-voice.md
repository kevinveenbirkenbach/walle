# 002 Voice

Somebody in the flat says "Hey walle, what is for dinner?" and hears the answer aloud, in the language of the question. Everybody in the room sees when walle can hear, because a light and a sign follow the open microphone. One button or one word makes him deaf.

Status: built and tested without a microphone. Every decision below is a proposal until the operator accepts it. The test on the real Pi is [tests/on-pi/voice.md](../../tests/on-pi/voice.md).

## What was tried

Two ways were tried on the same recordings, made with piper voices. B was tuned with some of them; the table under [Measured](#measured) uses recordings it had not met.

| | A: Hermes' own terminal surface | B: a small listener in front of his API |
| --- | --- | --- |
| Wake phrase "hey walle", English voices | 9 of 79 | 79 of 79 |
| Wake phrase "hey walle", German voices | 0 of 72 | 64 of 72 |
| Runs without a screen | only inside a pseudo terminal; without one `hermes` starts the gateway | yes, a plain systemd unit |
| Question in the same breath as the wake phrase | by its source code it closes the microphone, beeps and opens it again, so the first words are lost | keeps the microphone open, no word is lost |
| Mute that closes the device, by file and by button | not there | there |
| Voice follows the language of the question | no, one voice for all | yes |

Facts behind the table, read in the source of Hermes v1.0.8 and tried in its image:

- The sherpa engine of Hermes uses a small English keyword model and cuts the phrase into English word pieces. The German sound of "Walle" cannot be written with them. The setting `wake_word.sherpa.model_dir` accepts only models with such word pieces.
- The wake listener runs in the CLI, the TUI and the desktop app, not in the gateway. This matches the brief.

**What decided it: way A does not hear German.** The brief says to take A only if it does everything.

## Decisions

1. **Proposal: way B.** A service in walle's box hands the text to his API. It asks a Hermes profile of its own, named `room`, that has its own key, the same charter and only the tools `web_search` and `web_extract`. So nobody can start a command, change a file or make a job by talking, whatever the words are. The service has no key for the main profile. It asks for the list of tools before every question and sends nothing when there is one more than the settings allow.
2. **Proposal: sherpa-onnx with the phone based keyword model** `sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20` (Apache-2.0 upstream). It spells a phrase in sounds, so German and English "walle" are both on the list. It can only answer with a listed phrase, so no transcript exists before the wake phrase.
3. **Proposal: the transcript confirms the wake phrase.** After the wake phrase the local recogniser writes down the whole sentence. If the sentence does not start with the wake phrase, it is dropped and never reaches the agent.
4. **Proposal: sound stays in the box, checked for every question.** The listener asks the model gateway where `whisper-1` and `tts-1` lead, second choices included. It sends nothing when a way leads out of the containers named in the config. Only `speech.cloud = true` changes this.
5. **Proposal: German is spoken by the piper voice `de_DE-thorsten-medium`** (data set CC0). The core role `svc-ai-speech` has one English voice and ignores the field `voice`. `piper-tts` (GPL-3.0-or-later) runs as its own process and only while he speaks.
6. **Proposal: `muted` means that the device is closed,** whatever the reason: mute file, button, spoken word, pulled plug, broken light or stopped service. So the sign on the screen cannot lie.
7. **Proposal: the state `guest` closes the microphone too,** and the button does not end it. Only who set `guest` or wrote its name into the mute file ends it. An answer that has begun may end, so a guest is welcomed aloud.
8. **Proposal: a voice proves nothing.** Every question from the room carries the mark `[spoken in the room, speaker unknown]`, and the profile `room` cannot do what needs a chat account. The owner can give it more tools; then anybody in the room has them.
9. **Proposal: every question stands alone.** Nobody knows who speaks, so nobody hears what somebody else asked before. The price: "and tomorrow?" has to be a full question. What everybody in the flat may hear, such as the dinner plan, stands in a notebook that only the main profile and the owner write.
10. **Proposal: "walle, mute" works at any time,** also while he speaks. In 339 recordings with "Hey walle, mach bitte ..." and other questions it was never heard by mistake.
11. **Proposal: no sign, no hearing.** The microphone is open only while the light burns, or, when no light is fitted, while the screen shows his face or photos. A film, a dark screen or a pulled screen cable closes it.
12. **Proposal: a mute holds for every program.** A second service, `walle-mute`, closes the device files of microphones and cameras while the mute file or `guest` is there, and ends every program that still records after one second.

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
    named -->|yes| agent["walle's API, profile room"]
    agent --> hours{Quiet hours?}
    hours -->|no| speak[Speak in the language of the question]
    hours -->|soft| soft[Speak softly]
    hours -->|text| card[Show it on the screen]
    button[Button] --> file["/run/walle/mute"]
    chat[Chat or command] --> file
    file --> deaf
    file --> guard[Every other recorder is closed too]
    mic -.->|the kernel says it is open| light[Light]
```

## Measured

Every recording was made with piper voices. The sentences of the two rows with questions are new and no rule was built on them; their speakers and the other rows were met before. The recogniser was whisper small, as in the core role. Machine: four x86 cores, not the Pi. Only a question that the real listener sent to the agent counts; a bare call, "stop" and "mute" do not.

| Recordings | Clips | Wake phrase found | Reached the agent | Delay after the phrase, median |
| --- | --- | --- | --- | --- |
| "Hey walle" and a question, English voices | 14 | 14 | 12 of 14 questions | |
| "Hey walle" and a question, German voices | 28 | 26 | 15 of 28 questions | |
| "Hey walle", English, half of them alone | 20 | 20 | | 0.13 s |
| "Hey walle", German, half of them alone | 20 | 15 | | 0.38 s |
| "Hey walle" with German sounds, 20 more speakers | 20 | 18 | | 0.34 s |
| Something close: "Hey Alexa", "Wally ...", "Hey Walter" | 40 | 6 false alarms | 0 | |
| Television talk, 5 minutes | 32 | 0 false alarms | 0 | |
| "Walle, mute", both languages | 20 | 16 | | 0.34 s |

A false alarm means that he looks up and the recogniser in the box gets the sentence. It is dropped there. In 23 minutes of unbroken television talk this happened 16 times. With the first, looser rule for the transcript one of 696 such recordings got through: "bei Walle an der Weser". Now a sentence has to begin with a greeting and his name, and that one is refused. The price is paid by real calls that the recogniser spells oddly, such as "High-Wahl" or "Taiwan": they are dropped.

"Walle hat sich ..." or "In Walle gibt es ..." can sound like "walle, mute". That happened in 4 of 776 recordings. Then he is deaf until somebody presses the button or writes to him.

| What | Result |
| --- | --- |
| Processor while waiting | 4.3 percent of one core, with 88 seconds of television talk in real time; the guard 0.4 percent |
| Memory | 94 MB, the guard 27 MB |
| Packets while waiting | 0 in 90 seconds, counted for the user of the service, loopback included; 21 in 12 seconds with one question |
| Mute by file, command, spoken word | device closed after 0.05 s, before the command ended, 0.1 s after the phrase |
| Restart of the box while muted | the device is never opened, the sign says `muted` |
| `/run` full | "walle, mute" still works; the microphone stays closed until the state can be written again |
| Unplugged for 15 seconds | one line in the log, no restart of the service; back under another card number after at most 2 s |
| Service killed or frozen | the recorder ends with it, the sign says `muted`, back after 10 to 20 s |
| Full round with the real Hermes and a stand-in for his model | three of four were answered, twice German and once English, 2.4 to 3.1 s from the end of the question to the first sound; the fourth was dropped, because the recogniser wrote his name in another way |

Limits of these numbers: piper voices are cleaner than a room, and the Pi is slower. **German is the weaker language:** nearly every second German question has to be said again, and one English question in seven. Most of them wake him, but the recogniser writes his name in a way that also fits other words. High voices were missed more often, so test it with them. Whisper small needs several seconds per question on a Pi. The real numbers come from the test there.

One loss belongs to the keyword engine. It starts afresh after every 1.6 seconds without speech. When that moment falls onto "Hey", the call is lost: 36 of 800 English calls, spread over every position. A gentler restart was tried. It found every call in silence, but fewer in a noisy room, 352 instead of 375 of 400. So it was left out.

## Acceptance criteria

- [x] A spoken question is answered aloud in its own language, German and English, without switching.
- [x] Before the wake phrase at most two seconds of sound exist, in memory only, and no packet leaves the listener.
- [x] No sound leaves the box unless the owner sets `speech.cloud`.
- [x] Talk without the wake phrase never reaches the agent.
- [x] Mute by file, button and spoken word closes the device within one second and survives a restart.
- [x] A pulled plug gives one message, no crash loop, and he hears again when it is back.
- [x] The light follows the device as the kernel sees it. When the light cannot be switched, the microphone stays closed.
- [x] Without a light he hears only while the screen shows it. Without both the service does not start.
- [x] While the mute file is there, no program in the box records sound or pictures. A program that still does is ended.
- [x] A spoken question can only talk and look things up. It starts no command, and it finds nothing of an earlier question.
- [x] What was said before the wake phrase is cut off before the sound goes to the speech service.
- [x] A deploy that fails leaves the voice off, also after a restart.
- [x] `/run/walle/state.json` holds the agreed states and is replaced by rename.
- [x] In quiet hours he speaks softly or only shows the answer.
- [ ] On the Pi: all steps of [tests/on-pi/voice.md](../../tests/on-pi/voice.md) come out as written.

## Tests

- `make voice-test` drives the listener with pretend sound cards, a button, a light and stand-in services. It needs no model and no microphone.
- `make voice-bench CONFIG=<voice.toml> WAVES=<folder>` prints the first table above for any folder of recordings.
- [packets.sh](../../tests/voice/bench/packets.sh) counts on the Pi what the service sends.

How the parts fit together is in [docs/developer/voice.md](../developer/voice.md); how to use it is in [docs/guide/voice.md](../guide/voice.md).
