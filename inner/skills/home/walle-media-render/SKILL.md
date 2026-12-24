---
name: walle-media-render
description: Shared steps for your nightly pieces, from the text to a private video in your cloud. Use when walle-story-tell or walle-day-reflect sends you here, or when a nightly run is stuck.
---

# Nightly media

You make one piece per run: a text, its sound and a video with one still picture. The piece's own skill gives you the prompt rules and a table of values. This skill gives you the steps.

A night ends in one of two ways: everything is complete and private, or the owner gets one clear message about what failed. There is nothing in between.

The three nightly skills are yours alone and stay in your own repository.

## Rules

- When a step fails, stop. Do not repair the result by hand, do not lower a limit, do not skip the step.
- Use only the voice configured for you. When it does not answer, the night fails.
- Ask the text models in the order of the step "Text", never in another one.
- Every video is private. Never public, unlisted or internal.
- Never overwrite an earlier night, neither in the cloud nor on PeerTube.
- Never write a name into a prompt, a title, a report or a log. When a step finds a listed name, it tells you the line, not the name. Keep it that way.
- A run has two hours. After that, stop it and report.
- Claim only what you checked. A click or a notice on a page is no proof.

## Once, before the first night

1. Make the folder: `mkdir -p -m 700 /opt/data/nightly-media`.
2. Use your one private list, the one of the skill `walle-name-protect`: whoever leaves it is out of both at once. This program runs in the Hermes container and sees only `/opt/data`. So move the list there and leave a link in the old place, in the terminal of your box:

   ```bash
   DATA=/var/lib/docker/volumes/hermes_hermes_data/_data
   mv ~/.config/walle/private-words.txt "$DATA/private-words.txt"
   chown --reference="$DATA" "$DATA/private-words.txt"
   ln -s "$DATA/private-words.txt" ~/.config/walle/private-words.txt
   ```

   The list never leaves the box. Every line holds one entry: a name, a street without its house number, a mail address or a phone number. The program tells you the number of a line it cannot use.
3. Write the address of your PeerTube server into `/opt/data/nightly-media/peertube.txt`, and the name of LiteLLM among the providers of your Hermes into `/opt/data/nightly-media/litellm.txt`.
4. Create both `TARGET` folders in your Nextcloud, with the folders above them, and an empty `README.md` in each.
5. Ask each text model from the table in the step "Text" once for one harmless sentence:

   ```bash
   cd "$(mktemp -d)" && hermes chat -Q --ignore-rules -t todo -q "Write one sentence about a lamp." --provider "$PROVIDER" -m "$MODEL"
   ```

   Tell the owner which one fails: the provider does not know the name, or it has no access to the model.
6. Add one cron job per piece, in UTC, with the schedule from its table. The prompt only names the piece's skill. Set its delivery to your private Matrix chat with the owner, because a job without one reports to nobody.

## Values

| Value | Meaning |
| --- | --- |
| `DAY` | the UTC day that is over: `date -u -d yesterday +%F`, or the day the owner named |
| `SKILL` | the folder of this file |
| `NAMES` | `/opt/data/private-words.txt` |
| `PEERTUBE` | the address in `/opt/data/nightly-media/peertube.txt` |
| `LITELLM` | the provider name in `/opt/data/nightly-media/litellm.txt` |
| `SOUND` | the second path in the answer of the step `text` |
| `RUN`, `SCENE`, `TARGET` | from the table of the piece |
| `MIN_WORDS`, `MAX_WORDS`, `MIN_SECONDS`, `MAX_SECONDS` | from the table of the piece |

Every step of the program ends with 0 when it worked. Otherwise it ends with 1 and one sentence that says why. Put your own working files into `$RUN/scratch`; next to that folder lie only the results that go to the cloud, and the program refuses any other file there. Never touch the hidden files `.run` and `.sealed`: they are the lock and the record of what was checked. When you change a result after its step, the next step stops.

## 1. Start

```bash
python3 "$SKILL/scripts/nightly.py" start --date "$DAY" --names "$NAMES" --run "$RUN"
```

The run folder is the lock. When an older run is still open, the sentence tells its age and the command that clears it. Older than two hours means nobody works on it any more: clear it, start again and mention it in your report. Younger than that: stop and report, unless the owner tells you to clear it.

Now sign in to your Nextcloud with the skill `walle-form-fill` and look for a folder in `$TARGET` that begins with `$DAY`:

- It holds a manifest: the night is already done. Clear the run folder as in step 7 and stop.
- It holds no manifest: an earlier night broke off. Stop and report, the owner decides.

## 2. Text

1. Write the prompt from the piece's rules and these common ones into `$RUN/scratch/prompt.txt`:
   - Plain English text only: the title in the first line with at most 60 characters, an empty line, then paragraphs.
   - No Markdown, no lists, no stage directions, no preface, no comment.
   - No name of any person, no handle, no place. People are "the household" or "someone".
2. Check the prompt, because it goes to a model outside the house:

   ```bash
   python3 "$SKILL/scripts/nightly.py" prompt --names "$NAMES" --prompt "$RUN/scratch/prompt.txt"
   ```

   Here you may write the line it tells you anew, without the private part, and check again. After the second refusal the night fails.
3. Ask the text models in this order, until one answers:

   | Turn | `PROVIDER` | `MODEL` |
   | --- | --- | --- |
   | 1 | `$LITELLM` | `anthropic/claude-opus-5-6` |
   | 2 | `openai-codex` | `gpt-6.3-astra` |
   | 3 | `$LITELLM` | every other model it knows, the strongest first, the local ones last |

   Astra runs with the subscription of the owner and needs no key. Always name the provider: without it Hermes sends every name to its default, Codex, and Opus never answers. LiteLLM has its own list of replacements, so another model may write the text when Opus is not there.

   ```bash
   cd "$RUN/scratch" && hermes chat -Q --ignore-rules -t todo -q "$(cat "$RUN/scratch/prompt.txt")" --provider "$PROVIDER" -m "$MODEL" > "$RUN/scratch/draft.txt"
   ```

   A model did not answer when the command ends with another code than 0, even with text in the draft, or when the draft is empty. Then ask the next one with the same prompt; this is not a second text. When none of them answers, the night fails.

   Use this command and no other form of it. The folder keeps the Git history of a project out of the call, `--ignore-rules` keeps your charter and your memory at home, and `-t todo` keeps files, terminal and web away from it. A model pinned in the cron job is not enough, so it is named here.
4. Check the draft:

   ```bash
   python3 "$SKILL/scripts/nightly.py" text --run "$RUN" --names "$NAMES" --draft "$RUN/scratch/draft.txt" --min-words "$MIN_WORDS" --max-words "$MAX_WORDS"
   ```

5. Read the draft against the piece's own rules.

When the check or the reading fails, add the reason to the prompt, check the prompt and ask for one second text, again in the order above. There is only one second text per night, whatever the reason. After that the night fails.

The answer of the check names two paths: the transcript to speak and the sound file to make.

## 3. Sound

1. Speak the transcript, unchanged and complete, with the voice configured for you in Hermes. Write the result to `$RUN/scratch/speech.wav`. The speech tool cuts a text that is too long for the voice and only logs it. So speak a longer transcript in whole paragraphs, one after the other, and join the parts in their order.
2. Turn it into the sound file:

   ```bash
   ffmpeg -nostdin -y -i "$RUN/scratch/speech.wav" -ac 1 -ar 48000 -c:a libopus -b:a 48k -map_metadata -1 "$SOUND"
   ```

Start a job that may take longer than four minutes in the background and look at it in short calls.

## 4. Video

```bash
python3 "$SKILL/scripts/nightly.py" render --run "$RUN" --template "$SKILL/templates/living-room.svg" --scene "$SCENE" --min-seconds "$MIN_SECONDS" --max-seconds "$MAX_SECONDS"
python3 "$SKILL/scripts/nightly.py" check --run "$RUN" --names "$NAMES" --min-seconds "$MIN_SECONDS" --max-seconds "$MAX_SECONDS"
python3 "$SKILL/scripts/nightly.py" manifest --run "$RUN" --names "$NAMES" --min-seconds "$MIN_SECONDS" --max-seconds "$MAX_SECONDS"
```

- Run them one after the other, and stop at the first that fails.
- When the sound has the wrong length, you may use the second text of the night, with the wanted length in the prompt. Never stretch the sound.
- After `render`, look at the picture in the run folder: you can read the title and nothing is cut off.
- After `manifest`, change nothing in the run folder.

## 5. Nextcloud

1. Look at the sharing of `$TARGET` and the folders above it. When one has a public link, stop and report.
2. Create the folder `$TARGET/<name>` with `MKCOL`. `<name>` is the name of the transcript without `-en.md`.
3. Upload every file the manifest lists by WebDAV `PUT` from your signed-in browser session, with the header `If-None-Match: *`. Send each one as a `File` body and check its size before you send it: a selection in the web page can arrive empty. Do not upload the manifest yet.
4. Read each file back. Its size and its sha256 are the ones in the manifest.

## 6. PeerTube

1. Open `$PEERTUBE` and sign in to your account `walle` with the button for single sign-on and the skill `walle-form-fill`.
2. Upload the MP4 on the page `/videos/publish` with the CDP command `DOM.setFileInputFiles` on `#videofile`. Use a path your browser can see in its own file system. Set:
   - channel `walle_channel`, title `<title> (<DAY>)`, description `Made by walle, an AI agent.`, tag `walle`;
   - privacy **Private**, chosen by hand, because the form may keep another value;
   - comments and downloads off, publish after transcoding on.
3. Read it back from `/api/v1/videos/<id>`, for at most 20 minutes, until all of this is true:
   - signed in: privacy is `Private`, state is `Published`, and the length is the one of the sound within one second;
   - signed out: the same address answers with 401, 403 or 404.

When the video is ever anything but private, set it to private at once, or delete it when that fails. Then report it, even when you fixed it.

## 7. Finish

1. Upload the manifest into the same Nextcloud folder, in the same way, and read it back. It comes last: a night without a manifest is not complete.
2. Add one line to `$TARGET/README.md`: day, title, length, folder, the address of the private video and the text model you asked last. Keep all other lines, and send `If-Match` with the version you read.
3. Clear the run folder. The program does it, because a cron job may not run `rm -r`:

   ```bash
   python3 "$SKILL/scripts/nightly.py" clear --run "$RUN"
   ```

4. Report at most one line to the owner over Matrix: day, title, folder and the text model you asked last. LiteLLM may have put another one in its place, so do not claim more than that.

## When the night fails

- Send the owner one message over Matrix: the day, the piece, the step and the sentence of the step. Never paste the text of the piece.
- Say what is already in the cloud, what of it you checked as private, and what you did not check.
- Leave the run folder as it is. The next start tells its age and how to clear it.
