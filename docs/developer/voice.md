# Voice

How the voice service hears, asks and speaks. For the people in the flat there is [the guide](../guide/voice.md); why it is built this way is in [requirement 002](../requirements/002-voice.md).

## Parts

One Python program runs as `walle-voice.service` directly in the box, not in Docker. A second, small service, `walle-mute.service`, runs the same program as root and watches the mute file. The program uses the standard library plus sherpa-onnx, numpy and piper-tts in `/opt/walle-voice`.

| File | Job |
| --- | --- |
| [listener.py](../../scripts/voice/listener.py) | the loop: opens and closes the microphone, finds the wake phrase, collects the question |
| [turn.py](../../scripts/voice/turn.py) | one question to one answer, in its own thread |
| [phrase.py](../../scripts/voice/phrase.py) | decides from the transcript whether he was meant |
| [services.py](../../scripts/voice/services.py) | model gateway and his API; refuses a speech model outside this box, follows no redirect and no proxy |
| [state.py](../../scripts/voice/state.py) | `state.json` and the mute file |
| [panel.py](../../scripts/voice/panel.py) | button, light, and whether the screen shows the sign |
| `sound/` | sound card by name, `arecord`, `aplay`, piper, and the [guard](../../scripts/voice/sound/guard.py) of the mute file |
| `wake/` | keyword model, end of speech, the phrases as sounds |
| `box/` | installer, units, settings, and [room.sh](../../scripts/voice/box/room.sh), which makes the profile for the room |

## Rules the code keeps

- **Closed means closed.** Mute kills `arecord`, so the kernel closes the device. The loop looks at the mute file before and after it waits for each piece of sound, so every 80 ms, and once more before the sound of a question leaves the program.
- **Closed for everybody.** While the mute file or `guest` is there, the guard takes all rights from the device files of microphones, cameras and raw USB cameras ten times a second. After one second it ends every program that still holds one. Video decoders stay open. A program that runs as root can undo this for a moment, and programs outside the box are out of its reach.
- **The room has its own profile.** The service holds only the key of the Hermes profile `room`. Before each question it reads `/toolsets`; a tool that `agent.tools` does not name stops the question. It sends no conversation and `"store": false`. That list does not show every kind of tool, so `room.sh` refuses a tool list without `no_mcp` or with a name it does not know. Change the list only as [the guide](../guide/voice.md#what-he-can-do-by-voice) says and run `make deploy-voice` after it. An answer whose status is not `completed` is never spoken, and neither are the words Hermes puts in place of a missing answer. An `@` in a question becomes "at", because Hermes would read files for it.
- **Nothing from before the wake phrase.** The keyword engine tells when the first sound of the phrase came. The cut lies in the quietest moment of the half second before it. With talk right up to the phrase, up to 0.4 s of it stayed in the measurements; with a pause of 0.3 s nothing did.
- **Two seconds.** The list, the pipe and the buffer of the sound card together. A pipe holds at least one memory page, and that is 16 KB on a Raspberry Pi 5. Samples of 32 bits fill it in a quarter of a second, so 1.4 s are left for the list. The upper half of each sample is kept. A new speech detector is made for every question, because it keeps the sound it heard.
- **Nothing outlives the listener.** `arecord` and `gpioset` start through `setpriv --pdeathsig KILL`, so the kernel ends them with it.
- **The light is a process.** `gpioset` holds the line while the kernel reports an open microphone. The pin keeps its level after the process, so a second call writes the 0, also after a crash. The same call runs before every opening: when it fails, the microphone stays closed. When the kernel does not say whether a microphone is open, the light burns. Sound that was recorded while the light was dark is thrown away, so he hears about half a second after the light goes on. When the light stays dark for a second, the microphone closes.
- **A guest sign is never lost.** The state file is swapped, not overwritten. When the old file turns out to be `guest`, it is swapped back. The swap goes through one fixed name, `.state.json.aside`, so after a crash the next start finds the sign there and puts it back.
- **A mute is never taken from somebody else.** `unmute` moves the mute file away, looks whose it is and puts it back when it is not a person's. A person's wish goes into the copy under `/var/lib` first, also while a service mutes him, and counts even when `/run` has no room for the file. A mute file without a name that is younger than a second may still get one, so `unmute` waits until the second is over.
- **Files of others are not trusted.** No link is followed in `/run/walle`. A mute file that is not empty belongs to another service. A state file that cannot be read keeps him deaf until `walle-voice unmute`, which makes it readable or replaces it. Strange letters in the lists of the kernel do no harm.
- **No sign, no hearing.** Before every opening he tries whether the state can be written and the light switched. When one fails, the microphone stays closed. Without a light, `screen.seen` has to succeed at least every six seconds, and the sign is written anew before `screen.dark_seconds` are over, so that the screen stays lit.
- **Quiet hours are kept to the second.** A thread watches the clock while he speaks and ends `aplay` at once, also while piper still works on the next sentence. The rest of the answer goes to the screen.
- **No transcript in the log.** The log says what happened, never what was said.
- **Main loop never waits for a service.** Network, piper and playback run in the thread of the turn, a card for the screen in its own. systemd kills the service when the loop is silent for ten seconds.

## Shared files

| File | Written by | Rule |
| --- | --- | --- |
| `/run/walle/state.json` | this service: `idle`, `listening`, `thinking`, `speaking`, `muted` | replaced by rename. `guest` of another service stays and closes the microphone. `hot` stays while he is only idle; a question replaces it |
| `/run/walle/mute` | this service and every service that runs as root | while it exists nobody records. It holds the name of the service that made it, or nothing when a person did. The button and `unmute` remove only an empty one. A file that stays empty for a second counts as a person's |
| `/var/lib/walle-voice/keep/mute` | this service | brings the mute of a person back after a restart, before any service starts. A service that mutes him brings its own file back |

`muted` means that he cannot hear, also when the microphone is unplugged. Every other state than `muted` and `guest` means that he hears. While the microphone is closed, an answer that has begun may still end; the state stays `muted` then.

## Settings

`/etc/walle-voice/voice.toml` starts as a copy of [voice.toml.example](../../scripts/voice/box/voice.toml.example), which describes every setting. A missing or unknown setting stops the service with its name. Both keys are in their own files next to it, readable for root and the service only. `room.sh` makes the key of the profile `room` and copies model and model key of the main profile, so a change there needs `make deploy-voice` again. Every other line in the `.env` of the profile stays.

## Another wake phrase or language

1. Write the phrase as sounds into [keywords.txt](../../scripts/voice/wake/keywords.txt): English sounds as ARPAbet, others as pinyin, one spelling per line with boost, threshold and `@wake` or `@mute`. Every token must be in `tokens.txt` of the model.
2. Teach `phrase.py` how the recogniser writes the name. Add only spellings you saw in transcripts, and no word that people use for something else.
3. For a language, add it to `language.allowed` and add a table `[voice.<language>]`. Check the licence in the `MODEL_CARD` of a piper voice first.
4. Measure it as below. Use voices you did not tune with.

More spellings cost: they find more calls, but also more television talk.

## Measure it without a microphone

```bash
python3 -m venv /tmp/voice && /tmp/voice/bin/pip install --require-hashes -r scripts/voice/box/requirements.txt
. /tmp/voice/bin/activate
python3 -m tests.voice.bench.waves <plan.tsv> <folder>
python3 -m tests.voice.bench.gateway <whisper folder> <piper voice> &
make voice-bench CONFIG=<voice.toml> WAVES=<folder>
```

Each line of the plan holds group, file name, piper voice, speaker number and text, split by tabs. Names that end with `alone` hold no question. Every recording starts at another point of the 1.6 seconds after which the keyword engine starts afresh. The bench plays each recording to the real listener. "Reaches the agent" counts only questions that would really be sent; a bare call, "stop" and "mute" do not count. The second program stands in for the speech service; it prints the address for `speech.url`.

## Who may do what

- Anybody in the room may ask the profile `room`. It searches and reads public web pages; addresses inside the flat are refused by Hermes.
- `walle-mute` runs as root, without network, with the rights to change device files and to end programs.
- The service user `walle-voice` may use sound, GPIO, the shared folder and cards on the screen. It sees no other device, so no camera. systemd lets it reach only the loopback, where the kernel supports that. Does `speech.url` lead somewhere else, because the owner set `speech.cloud`? Then `systemctl edit walle-voice` has to allow the address with `IPAddressAllow=`.
- The command `walle-voice` needs root, because the settings are closed. `/run/walle` belongs to `walle-voice`; root may write there too, everybody else only reads.
- The text of a question goes to the agent, so a cloud model may read it. The sound does not.
