---
name: walle-nightly-media
description: Shared steps for your nightly pieces, from the text to a private video in your cloud. Use when walle-good-night-story or walle-daily-reflection sends you here, or when a nightly run is stuck.
---

# Nightly media

You make one piece per run: a text, its sound and a video with one still picture. The piece's own skill gives you the prompt rules and a table of values. This skill gives you the steps.

A night ends in one of two ways: everything is complete and private, or the owner gets one clear message about what failed. There is nothing in between.

## Rules

- When a step fails, stop. Do not repair the result by hand, do not lower a limit, do not skip the step.
- Use only the text model and the voice named below. When one of them does not answer, the night fails.
- Every video is private. Never public, unlisted or internal.
- Never overwrite an earlier night, neither in the cloud nor on PeerTube.
- Never write a name into a prompt, a title, a report or a log. When a step finds a listed name, it tells you the line, not the name. Keep it that way.
- A run has two hours. After that, stop it and report.

## Once, before the first night

1. Make the folder: `mkdir -p -m 700 /opt/data/nightly-media`.
2. Write the private name list `/opt/data/nightly-media/names.txt` with the owner. It holds the residents, the owner and frequent guests, one name per line. Give first name, last name and nickname a line each, and every spelling too. The list never leaves the box.
3. Add one cron job per piece, in UTC, with the schedule from its table. The prompt only names the piece's skill.

## Values

| Value | Meaning |
| --- | --- |
| `DAY` | the UTC day that is over: `date -u -d yesterday +%F`, or the day the owner named |
| `SKILL` | the folder of this file |
| `NAMES` | `/opt/data/nightly-media/names.txt` |
| `RUN`, `SCENE`, `TARGET` | from the table of the piece |
| `MIN_WORDS`, `MAX_WORDS`, `MIN_SECONDS`, `MAX_SECONDS` | from the table of the piece |

Every step of the program ends with 0 when it worked. Otherwise it ends with 1 and one sentence that says why. Put your own working files into `$RUN/scratch`; everything next to that folder goes to the cloud.

## 1. Start

```bash
python3 "$SKILL/scripts/nightly.py" start --date "$DAY" --names "$NAMES" --run "$RUN"
```

The run folder is the lock. When an older run is still open, the sentence tells its age. Older than six hours means nobody works on it any more: clear it as the sentence says, start again and mention it in your report. Younger than that: stop and report.

Now sign in to your Nextcloud with the skill `secure-browser-inputs` and look for a folder in `$TARGET` that begins with `$DAY`:

- It holds a manifest: the night is already done. Remove the run folder and stop.
- It holds no manifest: an earlier night broke off. Stop and report, the owner decides.

## 2. Text

1. Write the prompt from the piece's rules and these common ones into `$RUN/scratch/prompt.txt`:
   - Plain English text only: the title in the first line with at most 60 characters, an empty line, then paragraphs.
   - No Markdown, no lists, no stage directions, no preface, no comment.
   - No name of any person, no handle, no place. People are "the household" or "someone".
2. Make one call to the text model, without tools:

   ```bash
   hermes chat -Q -q "$(cat "$RUN/scratch/prompt.txt")" -m anthropic/claude-fable-5.2 > "$RUN/scratch/draft.txt"
   ```

   A model pinned in the cron job is not enough, so name it here.
3. Check the draft:

   ```bash
   python3 "$SKILL/scripts/nightly.py" text --run "$RUN" --names "$NAMES" --draft "$RUN/scratch/draft.txt" --min-words "$MIN_WORDS" --max-words "$MAX_WORDS"
   ```

4. Read the draft against the piece's own rules.

When the check or the reading fails, add the reason to the prompt and make one second call. There is only one second text per night, whatever the reason. After that the night fails.

The answer of the check names two paths: the transcript to speak and the sound file to make.

## 3. Sound

1. Speak the transcript, unchanged and complete, with the voice configured for you in Hermes. Write the result to `$RUN/scratch/speech.wav`.
2. Turn it into the sound file from step 2:

   ```bash
   ffmpeg -nostdin -y -i "$RUN/scratch/speech.wav" -ac 1 -ar 48000 -c:a libopus -b:a 48k -map_metadata -1 "$SOUND"
   ```

Start a job that may take longer than four minutes in the background and look at it in short calls.

## 4. Video

```bash
python3 "$SKILL/scripts/nightly.py" render --run "$RUN" --template "$SKILL/templates/living-room.svg" --scene "$SCENE" --min-seconds "$MIN_SECONDS" --max-seconds "$MAX_SECONDS"
python3 "$SKILL/scripts/nightly.py" check --run "$RUN" --min-seconds "$MIN_SECONDS" --max-seconds "$MAX_SECONDS"
python3 "$SKILL/scripts/nightly.py" manifest --run "$RUN"
```

- Run them one after the other, and stop at the first that fails.
- When the sound has the wrong length, you may use the second text of the night, with the wanted length in the prompt. Never stretch the sound.
- After `render`, look at the picture in the run folder: you can read the title and nothing is cut off.
- After `manifest`, change nothing in the run folder.

## 5. Nextcloud

1. Create the folder `$TARGET/<name>` with `MKCOL`. `<name>` is the name of the transcript without `-en.md`.
2. Upload every file the manifest lists with an authenticated WebDAV `PUT` and the header `If-None-Match: *`. Send the bytes of the file, not a selection in the web page. Do not upload the manifest yet.
3. Read each file back. Its size and its sha256 are the ones in the manifest.

## 6. PeerTube

1. Sign in to your PeerTube account `walle` with its entry in your browser vault. The entry holds the exact address.
2. Upload the MP4 on the page `/videos/publish` with the CDP command `DOM.setFileInputFiles` on `#videofile`. Set:
   - channel `walle_channel`, title `<title> (<DAY>)`, description `Made by walle, an AI agent.`, tag `walle`;
   - privacy **Private**, chosen by hand, because the form may keep another value;
   - comments and downloads off, publish after transcoding on.
3. Read it back from `/api/v1/videos/<id>`, for at most 20 minutes, until all of this is true:
   - signed in: privacy is `Private`, state is `Published`, and the length is the one of the sound within one second;
   - signed out: the same address answers with 401, 403 or 404.

When the video is ever anything but private, set it to private at once, or delete it when that fails. Then report it, even when you fixed it.

## 7. Finish

1. Upload the manifest into the same Nextcloud folder, in the same way, and read it back. It comes last: a night without a manifest is not complete.
2. Add one line to `$TARGET/README.md`: day, title, length, folder and the address of the private video. Keep all other lines, and send `If-Match` with the version you read.
3. Remove the run folder: `rm -r "$RUN"`.
4. Report at most one line to the owner: day, title and folder.

## When the night fails

- Send the owner one message: the day, the piece, the step and the sentence of the step. Never paste the text of the piece.
- Say what is already in the cloud, and that it is private.
- Leave the run folder as it is. The next start tells its age.
