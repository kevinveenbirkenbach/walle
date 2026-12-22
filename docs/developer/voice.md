# Voice

How the voice service hears, asks and speaks. For the people in the flat there is [the guide](../guide/voice.md); why it is built this way is in [requirement 002](../requirements/002-voice.md).

## Parts

One Python program runs as `walle-voice.service` directly in the box, not in Docker. It uses the standard library plus sherpa-onnx, numpy and piper-tts in `/opt/walle-voice`.

| File | Job |
| --- | --- |
| [listener.py](../../scripts/voice/listener.py) | the loop: opens and closes the microphone, finds the wake phrase, collects the question |
| [turn.py](../../scripts/voice/turn.py) | one question to one answer, in its own thread |
| [phrase.py](../../scripts/voice/phrase.py) | decides from the transcript whether he was meant |
| [services.py](../../scripts/voice/services.py) | model gateway and his API; refuses a speech model that is not local, follows no redirect and no proxy |
| [state.py](../../scripts/voice/state.py) | `state.json` and the mute file |
| [panel.py](../../scripts/voice/panel.py) | button and light |
| `sound/` | sound card by name, `arecord`, `aplay`, piper |
| `wake/` | keyword model, end of speech, the phrases as sounds |
| `box/` | installer, unit, settings |

## Rules the code keeps

- **Closed means closed.** Mute kills `arecord`, so the kernel closes the device. The loop looks at the mute file with every piece of sound, every 80 ms.
- **Two seconds.** 1.5 s in the list, 0.25 s in the pipe and 0.2 s in the sound card. A new speech detector is made for every question, because it keeps the sound it heard.
- **The light is a process.** `gpioset` holds the line while it lives. It starts when the kernel reports an open microphone and dies with the service.
- **No transcript in the log.** The log says what happened, never what was said.
- **Main loop never waits.** Network, piper and playback run in the thread of the turn. systemd kills the service when the loop is silent for ten seconds.

## Shared files

| File | Written by | Rule |
| --- | --- | --- |
| `/run/walle/state.json` | this service: `idle`, `listening`, `thinking`, `speaking`, `muted` | replaced by rename. `guest` of another service stays and closes the microphone. `hot` stays while he is only idle; a question replaces it |
| `/run/walle/mute` | anybody | while it exists nobody records. Its content names its owner, empty means a person |
| `/var/lib/walle/mute` | this service | the copy that brings the mute file back after a restart, before any service starts |

`muted` means that the microphone is closed, also when it is unplugged. Every other state than `muted` and `guest` means that he hears.

## Settings

`/etc/walle/voice/voice.toml` starts as a copy of [voice.toml.example](../../scripts/voice/box/voice.toml.example), which describes every setting. A missing or unknown setting stops the service with its name. Both keys are in their own files next to it, readable for root and the service only.

## Another wake phrase or language

1. Write the phrase as sounds into [keywords.txt](../../scripts/voice/wake/keywords.txt): English sounds as ARPAbet, others as pinyin, one spelling per line with boost, threshold and `@wake` or `@mute`. Every token must be in `tokens.txt` of the model.
2. Teach `phrase.py` how the recogniser writes the name.
3. For a language, add it to `language.allowed` and add a table `[voice.<language>]`. Check the licence in the `MODEL_CARD` of a piper voice first.
4. Make recordings with `python3 -m tests.voice.bench.waves <plan.tsv> <folder>` and run `make voice-bench`. Use voices you did not tune with.

More spellings cost: they find more calls, but also more television talk.

## Who may do what

- The service user `walle-voice` may use sound, GPIO and the shared folder, nothing else. systemd lets it reach only the loopback, where the kernel supports that.
- The members of the group `walle` may write the shared folder, so they can mute and unmute him.
- The text of a question goes to the agent, so a cloud model may read it. The sound does not.
