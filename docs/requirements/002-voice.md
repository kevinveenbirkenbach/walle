# 002 Voice

Somebody in the flat says "Hey walle, what is for dinner?" and hears the answer aloud, in the language of the question. Everybody in the room sees when walle can hear, because a light and a sign follow the open microphone. One button or one word makes him deaf.

Status: built and tested without a microphone. Decisions 13 and 14 are the owner's, from 23 December. Every other decision below is a proposal until the operator accepts it. The test on the real Pi is [tests/on-pi/voice.md](../../tests/on-pi/voice.md).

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
7. **Proposal: the state `guest` closes the microphone too,** and the button does not end it. Only who set `guest` or wrote its name into the mute file ends it. `guest` and every mute also drop a question he has not begun to answer: from then on its text goes nowhere, and no answer begins. An answer that has begun may end; only "walle, mute" ends that one too.
8. **Proposal: a voice proves nothing.** Every question from the room carries the mark `[spoken in the room, speaker unknown]`, and the profile `room` cannot do what needs a chat account. The owner can give it more tools; then anybody in the room has them. The two orders of decision 14 are no tools of the profile.
9. **Proposal: every question stands alone.** Nobody knows who speaks, so nobody hears what somebody else asked before. The price: "and tomorrow?" has to be a full question. What everybody in the flat may hear, such as the dinner plan, stands in a notebook that only the main profile and the owner write. Hermes still writes the text of every question into the list of sessions of the profile `room`, and no setting prevents that. Decision 13 says how long it stays.
10. **Proposal: "walle, mute" works at any time,** also while he speaks and right after "Hey". The keyword model hears it, so no other service is needed. Does the recogniser fail after "Hey walle"? Then nobody knows whether somebody said "mute", so he mutes himself until somebody unmutes him.
11. **Proposal: no sign, no hearing.** The microphone is open only while the light burns, or, when no light is fitted, while the screen shows his face or photos. A film, a dark screen or a pulled screen cable closes it.
12. **Proposal: a mute holds for every program.** A second service, `walle-mute`, closes the device files of microphones and cameras while the mute file or `guest` is there, and ends every program that still records after one second.
13. **Decided on 23 December: the text of a spoken question is deleted after one day.** Every night a timer deletes all sessions of the profile `room` whose last activity is older than a day, then the old requests and the old lines of the log. The command `prune` of Hermes does not help: it takes only sessions that have ended, and a question over the API never ends. So every session is deleted by its id, and Hermes packs the file afterwards, because deleted words stay in it until then. The same holds for the file `state.db-wal` next to it, which is emptied after that. A session that Hermes still works on goes the next night. When a text older than two days is still there, the run fails, and the next deploy stops too. This reaches neither the provider of the model nor a backup from before.
14. **Decided on 23 December: two fixed sentences do one thing each, without the AI model.** "Privatmodus" (English "privacy mode") switches guest mode on, and "Milch auf die Einkaufsliste" puts a thing on the shopping list. The profile `room` gets no new tool for it. The words are settings. Everybody in the room may say both, guests too, so the thing is only text, and there are at most five in ten minutes. Before the order for guest mode his microphone closes. Does guest mode come, then it alone keeps him deaf, so he hears again when it ends. Does it not come, then he stays muted until somebody unmutes him. He says that it worked only when the other side said so. When a thing went out and nobody confirmed it, he says that he is not sure, because it may still reach the list. Ending guest mode, reading the list and taking things off stay in the chat.
15. **Proposal of an agent, 24 December: a home without a room microphone has an honest state file too.** No service is added. `walle-mute` keeps `/run/walle/state.json` as long as the voice is not installed. It enforces the mute itself, so `idle` can only stand there while the mute really holds. The seven points under [Without a microphone](#without-a-microphone) belong to it.

Left out: the German streaming model of Kroko heard German best, but its licence is unclear and some sources call it non-commercial. Also left out: follow-up questions without the wake phrase, and recognising who speaks.

## Approach

```mermaid
flowchart TD
    mic[Microphone] -->|80 ms pieces| ring[Last two seconds, in memory]
    ring --> spot{Wake phrase?}
    spot -->|no| ring
    spot -->|"walle, mute"| deaf[Device closed, mute file written]
    spot -->|"hey walle"| question[Collect the question until silence]
    question -->|"hey walle, mute"| deaf
    question --> where{Speech service in the box?}
    where -->|no, or it fails| deaf
    where -->|yes| words[whisper-1 writes the words]
    words --> named{Starts with the wake phrase?}
    named -->|no| drop[Throw the words away]
    named -->|yes| privacy{Asks for guest mode?}
    privacy -->|yes| own[He closes his microphone]
    own --> house[Program for daily life does the order]
    privacy -->|no| muted{Muted or a guest since then?}
    muted -->|yes| drop
    muted -->|no| list{Names a thing for the shopping list?}
    list -->|yes| house
    house -->|done, failed or unsure, as a fixed sentence| hours
    list -->|no| agent["walle's API, profile room"]
    agent --> late{Muted or a guest since then?}
    late -->|yes| drop
    late -->|no| hours{Quiet hours?}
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

"Walle hat sich ..." or "In Walle gibt es ..." can sound like "walle, mute". That happened in 4 of 776 recordings. Then he is deaf until somebody presses the button or writes to him. In 339 recordings with "Hey walle, mach bitte ..." and other questions it was never heard by mistake.

These numbers are older than one change: since then he also hears "mute" in one breath with "Hey walle", with a second copy of the keyword model. So three things are not measured yet: how often he hears "Hey walle, mute", how often he takes a question for it by mistake, and how much memory the second copy needs.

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
- [x] No sound of the microphone in the room leaves the box unless the owner sets `speech.cloud`.
- [x] Talk without the wake phrase never reaches the agent.
- [x] Mute by file, button and spoken word closes the device within one second and survives a restart.
- [x] A mute or a guest that comes after a question stops it before it reaches the agent, and no answer begins.
- [x] When the speech service fails after the wake phrase, the microphone stays closed until somebody unmutes him.
- [x] "Hey walle, Privatmodus" switches guest mode on without the AI model. He is deaf before the order goes out, and also when it fails. When guest mode ends, he hears again.
- [x] "Hey walle, Milch auf die Einkaufsliste" puts exactly this thing on the list without the AI model. A question about the list, a "no" or a story puts nothing on it.
- [x] Without a clear yes of the program for daily life within 20 seconds he never says that it worked. The sixth thing in ten minutes is refused (`test_services.py`).
- [ ] After the nightly run no text of a spoken question is older than a day, also not inside the file of the store or `state.db-wal` next to it. The one exception is a question that Hermes cannot delete that night: the run says on the first day how many there are and tries again the next night, and it fails when one is older than two days.
- [x] The nightly run touches no other profile. Without the profile `room` it deletes nothing and fails.
- [x] A pulled plug gives one message, no crash loop, and he hears again when it is back.
- [x] The light follows the device as the kernel sees it. When the light cannot be switched, the microphone stays closed.
- [x] Without a light he hears only while the screen shows it. Without both the service does not start.
- [x] While the mute file is there, no program in the box records sound or pictures. A program that still does is ended.
- [x] A spoken question can only talk and look things up. Apart from the two fixed sentences it starts no command, and it finds nothing of an earlier question.
- [x] What was said before the wake phrase is cut off before the sound goes to the speech service.
- [x] A deploy that fails leaves the voice off, also after a restart.
- [x] `/run/walle/state.json` holds the agreed states and is replaced by rename.
- [x] In quiet hours he speaks softly or only shows the answer.
- [ ] On the Pi: all steps of [tests/on-pi/voice.md](../../tests/on-pi/voice.md) come out as written.

### Without a microphone

Proposal of an agent, 24 December. No decision of the owner stands behind it.

- [x] The guard `walle-mute` writes the state with the code the voice uses. `python3 -m unittest tests.household.cozmo.privacy.test_idle` proves this and the next three points.
- [x] `idle` stands in the file only while nobody muted walle, guest mode answers and no guest is here. Else the file says `closed`, `muted` or `guest`. With `closed` it gives the reason, and Cozmo repeats it.
- [x] The guard shows every second that it lives. When it dies or hangs, the camera closes within three seconds, whoever wrote the state. After a start of the box it is closed until the guard has looked.
- [x] While the voice is installed, the guard writes nothing. It takes its own `idle` back before the voice starts.
- [x] `make deploy-privacy` installs it without models, packages of the voice or a sound card. `python3 -m unittest tests.household.cozmo.privacy.test_install` proves it.
- [x] When the file is missing, Cozmo names this command.
- [ ] In a Debian 13 box with systemd: start, guest, mute, a killed guard, a hanging guard, a restart, and the voice installed and removed again come out as written.

## Tests

- `make voice-test` drives the listener with pretend sound cards, a button, a light and stand-in services. It needs no model and no microphone.
- `make voice-bench CONFIG=<voice.toml> WAVES=<folder>` prints the first table above for any folder of recordings.
- [packets.sh](../../tests/household/voice/bench/packets.sh) counts on the Pi what the service sends.

How the parts fit together is in [docs/developer/voice.md](../developer/voice.md); how to use it is in [docs/household/voice.md](../household/voice.md).
