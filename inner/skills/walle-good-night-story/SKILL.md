---
name: walle-good-night-story
description: Create private nightly bedtime story media.
version: 0.1.0
author: Kevin Veen-Birkenbach, Walle
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [bedtime, story, audio, video, fable, nextcloud, peertube, cron]
    related_skills: [model-choice]
---

# Walle Good-Night Story

Create one humorous, emotional English bedtime story per night. In it, the things of a living room turn out to have quiet inner lives. The story ends with one gentle moral. The skill produces an exact transcript, OGG/Opus audio and a one-shot MP4. It archives them in Nextcloud and uploads the video to PeerTube as a private video. This is a personal skill of Walle. It is not a shared skill, so keep it in `kevinveenbirkenbach/walle` and do not copy it to `kevinveenbirkenbach/skills`.

## When to Use

- The daily cron job at `0 0 * * *` UTC.
- A manual request for a story with an explicit `YYYY-MM-DD`.
- Do not use it for the philosophical monologue (`walle-daily-reflection`), for incident reports, or for stories about real residents or guests.

## Prerequisites

- Text: `anthropic/claude-fable-5.2`, passed explicitly through the Hermes CLI. A cron model pin alone is not enough, and there is no silent fallback model. If Fable is unavailable, fail closed.
- Voice: the narrator provider and existing narrator voice configured for Walle. Read them from the Hermes TTS configuration and never choose a new voice. If they cannot be resolved, fail closed.
- Tools: `ffmpeg`, `ffprobe`, `flock`, `sha256sum`, `curl`, `jq`.
- Scene template: `templates/living-room.svg` next to this skill. It has the placeholders `{{SCENE}}` (`sofa` or `bookcase`) and `{{TITLE}}`. If it is missing, fail closed.
- Accounts: Nextcloud and PeerTube (`video.veen.world`, account `walle`, channel `walle_channel`). Authenticate only through `browser_vault`, and never bridge KeePass secrets through a terminal.
- Paths: all work happens under `$HERMES_HOME/work/good-night-story/<DATE>/`. The lock file is `$HERMES_HOME/locks/walle-good-night-story.lock`.
- Cron: `cronjob_manage` with schedule `0 0 * * *`, timezone UTC, this skill attached, and a self-contained prompt that names the Fable model.

## Procedure

1. **Lock.** Run everything under `flock -n` on the lock file. If the lock is held, exit without side effects and report "overlap, skipped". The lock is released automatically when the process ends, so no stale lock can block later runs.
2. **Date and idempotency.** `DATE` is the UTC calendar day that just ended (or the explicit manual date). If `/Walle Tagebuch/Evening Stories/<DATE>-*` already exists in Nextcloud with all artifacts, stop with "already done". Never overwrite or regenerate.
3. **Deterministic seed.** Let `N` be the day ordinal of `DATE`.
   - Scene: `bookcase` if `N` is odd, else `sofa`.
   - Object: `["sofa cushion","floor lamp","wall clock","rug","bookcase","houseplant","curtain","remote control"][N % 8]`.
   - Theme: `["rest","forgiveness","patience","being useful","the dark","memory","difference","letting go"][N % 8]`.
   - The same date always yields the same seed.
4. **Write the text (one Fable call).** Run `hermes chat -Q -q "<prompt>" -m anthropic/claude-fable-5.2`, adding the configured `--provider` if one is needed. This is the only LLM call. The prompt, which you assemble from the seed:
   - English bedtime story of 1,000–1,200 words.
   - Warm, funny and emotional. Metaphysical reflection on whether and how the living room's objects have inner lives, with the seed object as the heart. Say honestly that this is imagination, not a claim.
   - Walle, a small household robot, may appear seated on the sofa or near the bookcase as a quiet observer. It has no name beyond "the robot".
   - No personal names of any human. Refer to people only as "the household", "someone" or "the sleeper". No real events or private details.
   - The final paragraph holds one clear, gentle moral in one sentence, then two quiet closing sentences suited to sleep.
   - Output plain text only: the title on the first line, a blank line, then paragraphs. No Markdown markup, no stage directions, no preface and no commentary.
5. **Validate the text, with no tokens spent.**
   - 850–1,300 words by `wc -w`.
   - A non-empty title.
   - No resident or operator name. Read the private name list `/opt/data/private/names.txt`, one name per line, compared as whole words without case. It lives only on your data volume. If it is missing or empty, fail closed.
   - No Markdown characters (`#`, `*`, `` ` ``) after the title line.
   - If a check fails, allow one regeneration that adds the failed constraint to the prompt. If it fails again, fail closed.
6. **Save the transcript.** Write `<DATE>-<kebab-title>-en.md` byte-for-byte as the exact narration, so the text read aloud is identical to the transcript. Record its `sha256`.
7. **Render the audio.** Send the transcript file unchanged to the configured TTS, with the same provider and voice as the diary. Convert to `<DATE>-<kebab-title>-en.ogg` with `ffmpeg -c:a libopus -b:a 48k -ar 48000 -ac 1`. Accept only if `ffprobe` reports codec `opus` and a duration of 420–600 s. If the duration is out of range, fail closed. Do not time-stretch.
8. **Render the picture and the one-shot video.**
   - Fill the template with the scene and title, then rasterize it once to `scene.png` (1280×720) with the headless Chrome or `rsvg-convert` already on the Pi.
   - Run exactly one ffmpeg invocation:
     `ffmpeg -loop 1 -framerate 5 -i scene.png -i story.ogg -c:v libx264 -tune stillimage -preset veryfast -pix_fmt yuv420p -r 5 -c:a aac -b:a 96k -shortest -movflags +faststart <DATE>-<kebab-title>-en.mp4`
   - There are no per-frame renders and no scene cuts. The result is one continuous shot of Walle in the living room.
9. **Local gate.** Before any upload, verify that all files are non-empty. The MP4 must have h264 video and AAC audio, 1280×720, with a duration within ±1 s of the OGG. Extract one frame and confirm it is non-empty. Any failure stops the run here and nothing is uploaded.
10. **Upload to Nextcloud.**
    - Create `/Walle Tagebuch/Evening Stories/<DATE>-<kebab-title>/`. If it exists, stop and inspect.
    - Upload the transcript, OGG, MP4 and `scene.png` by authenticated WebDAV `PUT`.
    - Send each file as a `File`/binary body whose source size was checked first.
    - Never use a UI selection as proof.
11. **Verify Nextcloud.** Run `PROPFIND` for every file. `getcontentlength` must equal the local byte size, and the MIME types must be `text/markdown`, `audio/ogg`, `video/mp4` and `image/png`. Then re-download the transcript and compare its `sha256` with the one from step 6.
12. **Upload to PeerTube, private.**
    - Log in with the SSO button and `browser_vault`. Never type credentials or codes.
    - Open `https://video.veen.world/videos/publish` and attach the MP4 with CDP `DOM.setFileInputFiles` on `#videofile`, using a path visible inside the browser's own filesystem.
    - Channel: `walle_channel`. Title: the story title. Description: one fictional-story sentence, with no names. Tags: `bedtime`, `story`, `walle`.
    - Set Privacy to **Private** explicitly, never Public, Unlisted or Internal. Enable "Publish video after transcoding", then press Save.
13. **Verify PeerTube.** Read the short UUID from the URL. Fetch `GET /api/v1/videos/<uuid>` with the logged-in session. Accept only when `privacy.label == "Private"` and `state.label == "Published"` (transcoding done), and when the duration matches the local file within ±1 s. Fetch the same URL without authentication and require a non-200 status. If the video is ever not Private, set it to Private immediately, or delete it if that is impossible, and report the error.
14. **Manifest and index.**
    - Create `manifest.json` containing: date, title, word count, model, voice, durations, byte sizes, sha256 values, and the PeerTube watch URL as text. Upload it once and verify it as in step 11.
    - Append the date, title, duration and filenames to `/Walle Tagebuch/Evening Stories/README.md`, in chronological order. Keep every existing line.
15. **Report.** Send the operator one short Matrix line with the title, duration, Nextcloud folder link and PeerTube private-video status. Do not create a public share link unless the operator asks. Never paste the story into chat. Report on failure too, with the exact blocker.

## Verification

The run counts as complete only if all of these hold, each shown by real command output:

- 850–1,300 words, no denylisted name, one moral in the last paragraph.
- Transcript hash equals the TTS input hash.
- OGG is Opus, 420–600 s. MP4 is h264+AAC, within ±1 s of the audio.
- Nextcloud byte sizes and MIME types match for transcript, OGG, MP4, PNG and manifest.
- PeerTube reports `Private` and `Published`, and anonymous access fails.
- The README index lists the date and title.

Report each state (local, Nextcloud, PeerTube) independently. Never claim a state that was not verified.

## Pitfalls

- Fail closed on every error: no partial publication, no fallback model, no overwrite, no public privacy. Keep the staging folder for inspection and report the blocker.
- Local files can be correct while the upload is zero-byte. WebDAV `getcontentlength` is the only gate.
- A folder date with a malformed year token is wrong. Always write four-digit `YYYY-MM-DD` followed by the kebab-case title.
- The PeerTube privacy dropdown can keep its default. Select Private explicitly and re-read it through the API.
- Duration drifts with text length. If audio falls outside 7–10 minutes, regenerate the text once with a corrected length. Do not stretch audio.
- Do not use real events, resident names or guest data. The story is fiction, and any claim about the objects' inner lives must stay marked as imagination.
- Cron model pins are not enough. Pass the Fable model on the command line, and never claim Fable if the CLI answered with another model.
- Do not run long ffmpeg or TTS jobs in a foreground call longer than about four minutes. Start them in the background, log to a file and poll it in short calls.
- Never print passwords, tokens, TOTP codes or private share credentials, and never read the vault bootstrap secret in a terminal.
