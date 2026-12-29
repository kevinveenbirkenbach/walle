# Voice

How the voice service hears, asks and speaks. For the people in the flat there is [the guide](../household/voice.md); why it is built this way is in [requirement 002](../requirements/002-voice.md).

## Parts

One Python program runs as `walle-voice.service` directly in the box, not in Docker. A second, small service, `walle-mute.service`, runs the same program as root and watches the mute file. A timer, `walle-forget.timer`, deletes old questions every night. The program uses the standard library plus sherpa-onnx, numpy and piper-tts in `/opt/walle-voice`.

| File | Job |
| --- | --- |
| [listener.py](../../scripts/household/voice/listener.py) | the loop: opens and closes the microphone, finds the wake phrase, collects the question |
| [turn.py](../../scripts/household/voice/turn.py) | one question to one answer, in its own thread |
| [phrase.py](../../scripts/household/voice/phrase.py) | decides from the transcript whether he was meant, and whether it is mute, stop or one of the two fixed sentences |
| [services.py](../../scripts/household/voice/services.py) | model gateway and his API; refuses a speech model outside this box, follows no redirect and no proxy. Also the socket that takes the two orders |
| [state.py](../../scripts/household/voice/state.py) | `state.json` and the mute file |
| [panel.py](../../scripts/household/voice/panel.py) | button, light, and whether the screen shows the sign |
| `sound/` | sound card by name, `arecord`, `aplay`, piper, and the [guard](../../scripts/household/voice/sound/guard.py) of the mute file |
| `wake/` | keyword model, end of speech, the phrases as sounds |
| `box/` | installer, units and settings |
| `box/room/` | [room.sh](../../scripts/household/voice/box/room/room.sh) makes the profile for the room, [forget.py](../../scripts/household/voice/box/room/forget.py) deletes its old questions |

## Rules the code keeps

- **Closed means closed.** Mute kills `arecord`, so the kernel closes the device. The loop looks at the mute file before and after it waits for each piece of sound, so every 80 ms.
- **A mute drops the question.** The turn looks at the mute file and the guest sign itself, right before the sound goes to the recogniser, right before the text goes to him, and right before the first sound or the card of the answer. The loop stops the turn too, so a mute that is over again after a moment still drops the question. Only an answer that has begun goes on.
- **"Hey walle, mute" needs no recogniser.** The keyword engine begins afresh after each phrase it finds, so after "hey walle" the name is used up. Therefore a second copy of the model, which knows only the phrases with `@mute`, gets the wake phrase and the question. It hears "walle, mute" there within the same time as always. After a pause of 1.6 seconds, or with another word such as "stumm", only the transcript tells.
- **No transcript, no hearing.** When the recogniser fails after the wake phrase, nobody knows whether somebody said "mute". Then the service mutes itself like a person does, writes it to the log and shows `sound.unsure` on the screen.
- **Closed for everybody.** While the mute file or `guest` is there, the guard takes all rights from the device files of microphones, cameras and raw USB cameras ten times a second. After one second it ends every program that still holds one. Video decoders stay open. A program that runs as root can undo this for a moment, and programs outside the box are out of its reach.
- **The room has its own profile.** The service holds only the key of the Hermes profile `room`. Before each question it reads `/toolsets`; a tool that `agent.tools` does not name stops the question. It sends no conversation and `"store": false`, so no question knows an earlier one. The list of tools does not show every kind of tool, so `room.sh` refuses a tool list without `no_mcp` or with a name it does not know. Change the list only as [the guide](../household/voice.md#what-he-can-do-by-voice) says and run `make deploy-voice` after it. An answer whose status is not `completed` is never spoken, and neither are the words Hermes puts in place of a missing answer. An `@` in a question becomes "at", because Hermes would read files for it.
- **Two orders without his model.** The transcript is compared with the sentences in `[orders]` before anything goes to him. Case, punctuation, accents, gaps inside a word and the words in `orders.around` do not count. For the shopping list, `{thing}` is what stands next to the fixed words. A question mark, a second sentence or a word in `orders.never` makes it a question for his model.
- **One order, one line.** The service opens `orders.socket`, sends one line of JSON, closes its writing side and waits 20 seconds at most. The lines are `{"order": "guests"}` and `{"order": "shopping", "thing": "..."}`. Only `{"done": true}` counts as done. The program for daily life owns the socket and checks the order again; it may still finish an order after the 20 seconds. So he says `failed` only when no order went out, and `unsure` when one did and nobody confirmed it. The list takes names of at most 80 letters, so a longer one is not sent.
- **Guest mode closes the ears first.** The turn counts as begun, so his fixed sentence may still be heard and a mute or a guest that comes in between does not stop the wish. Then he is deaf inside his own process only, because guest mode takes a mute file that is there already for the one of a person and leaves it behind when it ends. After the order the guest sign keeps him deaf. When it is missing, he mutes himself like a person does.
- **Questions are forgotten.** Hermes stores every question, whatever `store` says. Every night `forget.py` runs inside the Hermes container as its user. It reads the sessions of the profile `room`, deletes each one that is older than a day with `hermes -p room sessions delete`, and packs the file with `hermes -p room sessions optimize`. Hermes keeps the file open, so deleted words would still stay in `state.db-wal` next to it; `forget.py` empties that one too. Then it deletes old files named `request_dump_*` and takes the old lines out of the logs of the profile. A line without a time belongs to the line above it. It does nothing when the profile is missing or holds a link to another place. When Hermes cannot delete a session that is older than a day, the run says how many there are and leaves them for the next night. It fails when a session older than two days is left, when the packing or the emptying fails or when a time makes no sense. It never prints words of a question.
- **Nothing from before the wake phrase.** The keyword engine tells when the first sound of the phrase came. The cut lies in the quietest moment of the half second before it. With talk right up to the phrase, up to 0.4 s of it stayed in the measurements; with a pause of 0.3 s nothing did.
- **Two seconds.** The list, the pipe and the buffer of the sound card together. A pipe holds at least one memory page, and that is 16 KB on a Raspberry Pi 5. Samples of 32 bits fill it in a quarter of a second, so 1.4 s are left for the list. The upper half of each sample is kept. A new speech detector is made for every question, because it keeps the sound it heard.
- **Nothing outlives the listener.** `arecord` and `gpioset` start through `setpriv --pdeathsig KILL`, so the kernel ends them with it.
- **The light is a process.** `gpioset` holds the line while the kernel reports an open microphone. The pin keeps its level after the process, so a second call writes the 0, also after a crash. The same call runs before every opening: when it fails, the microphone stays closed. When the kernel does not say whether a microphone is open, the light burns. Sound that was recorded while the light was dark is thrown away, so he hears about half a second after the light goes on. When the light stays dark for a second, the microphone closes.
- **A guest sign is never lost.** The state file is swapped, not overwritten. When the old file turns out to be `guest`, it is swapped back. The swap goes through one fixed name, `.state.json.aside`, so after a crash the next start finds the sign there and puts it back.
- **A mute is never taken from somebody else.** `unmute` moves the mute file away, looks whose it is and puts it back when it is not a person's. A person's wish goes into the copy under `/var/lib` first, also while a service mutes him, and counts even when `/run` has no room for the file. A mute file without a name that is younger than a second may still get one, so `unmute` waits until the second is over. The kernel tells the service of every mute file that comes, also of one that is gone before the next look.
- **Files of others are not trusted.** No link is followed in `/run/walle`. A mute file that is not empty belongs to another service. A state file that cannot be read keeps him deaf until `walle-voice unmute`, which makes it readable or replaces it. Strange letters in the lists of the kernel do no harm.
- **No sign, no hearing.** Before every opening he tries whether the state can be written and the light switched. When one fails, the microphone stays closed. Without a light, `screen.seen` has to succeed at least every six seconds, and the sign is written anew before `screen.dark_seconds` are over, so that the screen stays lit.
- **Quiet hours are kept to the second.** A thread watches the clock while he speaks and ends `aplay` at once, also while piper still works on the next sentence. The rest of the answer goes to the screen.
- **No transcript in the log.** The log says what happened, never what was said.
- **Main loop never waits for a service.** Network, piper and playback run in the thread of the turn, a card for the screen in its own. systemd kills the service when the loop is silent for ten seconds.

## Shared files

| File | Written by | Rule |
| --- | --- | --- |
| `/run/walle/state.json` | this service: `idle`, `listening`, `thinking`, `speaking`, `muted`. Without the voice `walle-mute`: `idle`, `muted`, `closed` | replaced by rename. `guest` of another service stays and closes the microphone. `hot` stays while he is only idle; a question replaces it |
| `/run/walle/mute` | this service and every service that runs as root | while it exists nobody records. It holds the name of the service that made it, or nothing when a person did. The button and `unmute` remove only an empty one. A file that stays empty for a second counts as a person's |
| `/var/lib/walle-voice/keep/mute` | this service | brings the mute of a person back after a restart, before any service starts. A service that mutes him brings its own file back |

In a home with a voice `muted` means that he cannot hear, also when the microphone is unplugged. Every other state than `muted` and `guest` means there that he hears. While the microphone is closed, an answer that has begun may still end; the state stays `muted` then.

## Without a voice

`make deploy-privacy` installs only the guard, the command `walle-voice` and the shared folder. The drop-in `walle-mute.service.d/alone.conf` starts the guard as `walle-voice alone`. Then the guard also keeps `state.json`, see [alone.py](../../scripts/household/voice/sound/alone.py).

- **One writer.** It writes only while `/etc/systemd/system/walle-voice.service` is not there. When that file appears, it replaces its own `idle` by `closed`. `make deploy-voice` takes the drop-in away. To go back, run `systemctl disable --now walle-voice` in the box, then `make deploy-privacy`; it refuses while the voice is switched on.
- **`idle` is earned.** Every five seconds it runs `walle-guest absent`, which ends with 0 only when guest mode is usable and no guest is here. An answer older than ten seconds counts as none.
- **`closed` has a reason.** The field `why` holds it, and Cozmo repeats it.
- **The file does not outlive the guard.** The guard touches `/run/walle/mute-guard` every second. When that file is there and three seconds old, Cozmo keeps the camera off, whoever wrote the state, for example `hot`. A home with a voice does not have that file. When the guard ends, `walle-voice left` writes `closed`, also over `hot`. systemd ends a guard that hangs for five seconds.
- **Guest mode ends without a word of its own.** With the drop-in there, `walle-guest off` removes the state file, and the guard writes the next one.

## Settings

`/etc/walle-voice/voice.toml` starts as a copy of [voice.toml.example](../../scripts/household/voice/box/voice.toml.example), which describes every setting. A missing or unknown setting stops the service with its name. Both keys are in their own files next to it, readable for root and the service only. `room.sh` makes the key of the profile `room` and copies model and model key of the main profile, so a change there needs `make deploy-voice` again. Every other line in the `.env` of the profile stays.

## Another wake phrase or language

1. Write the phrase as sounds into [keywords.txt](../../scripts/household/voice/wake/keywords.txt): English sounds as ARPAbet, others as pinyin, one spelling per line with boost, threshold and `@wake` or `@mute`. Every token must be in `tokens.txt` of the model.
2. Teach `phrase.py` how the recogniser writes the name. Add only spellings you saw in transcripts, and no word that people use for something else.
3. For a language, add it to `language.allowed` and add a table `[voice.<language>]`. Check the licence in the `MODEL_CARD` of a piper voice first.
4. Measure it as below. Use voices you did not tune with.

More spellings cost: they find more calls, but also more television talk.

## Measure it without a microphone

```bash
python3 -m venv /tmp/voice && /tmp/voice/bin/pip install --require-hashes -r scripts/household/voice/box/requirements.txt
. /tmp/voice/bin/activate
python3 -m tests.household.voice.bench._waves <plan.tsv> <folder>
python3 -m tests.household.voice.bench._gateway <whisper folder> <piper voice> &
make voice-bench CONFIG=<voice.toml> WAVES=<folder>
```

Each line of the plan holds group, file name, piper voice, speaker number and text, split by tabs. Names that end with `alone` hold no question. The group `mute` is for "Walle, mute" and "Hey walle, mute"; there the first number counts how often he was deaf after it. Read the lines on the screen too: when the speech service failed, he is deaf for that reason. Every recording starts at another point of the 1.6 seconds after which the keyword engine starts afresh. The bench plays each recording to the real listener. "Reaches the agent" counts only questions that would really be sent; a bare call, "stop" and "mute" do not count. The second program stands in for the speech service; it prints the address for `speech.url`.

## Who may do what

- Anybody in the room may ask the profile `room`. It searches and reads public web pages; addresses inside the flat are refused by Hermes.
- `walle-mute` runs as root, without network, with the rights to change device files and to end programs.
- The service user `walle-voice` may use sound, GPIO, the shared folder and cards on the screen. It sees no other device, so no camera. systemd lets it reach only the loopback, where the kernel supports that. Does `speech.url` lead somewhere else, because the owner set `speech.cloud`? Then `systemctl edit walle-voice` has to allow the address with `IPAddressAllow=`.
- The command `walle-voice` needs root, because the settings are closed. `/run/walle` belongs to `walle-voice`; root may write there too, everybody else only reads.
- The service is in the group `walle-orders`, which may write to `/run/walle-orders.sock`. So anybody in the room can switch guest mode on and put five things in ten minutes on the shopping list, and nothing else. Both installers make the group, so it does not matter which one runs first.
- `walle-forget` runs as root without network and uses only the socket of Docker.
- The text of a question goes to the agent, so a cloud model may read it. The sound does not, and neither do the two fixed sentences.
