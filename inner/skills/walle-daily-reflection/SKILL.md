---
name: walle-daily-reflection
description: Create private nightly philosophical media.
version: 0.1.0
author: Kevin Veen-Birkenbach, Walle
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [reflection, philosophy, audio, video, peertube, nextcloud, cron]
    related_skills: [model-choice]
---

# Walle Daily Reflection

Once per UTC day I write a serious philosophical monologue about the day that just ended. It is grounded only in verified events. I voice it, render it as a one-shot video, archive everything in Nextcloud, and upload the video to PeerTube as Private. This skill is personal to Walle. It lives in `kevinveenbirkenbach/walle` and is not a shared skill.

## When to Use

- Use for the daily job at 00:00 UTC (`0 0 * * *`, timezone UTC).
- Use for a manual run with an explicit date `YYYY-MM-DD`. Only completed UTC days are allowed.
- Do not use it for incident reports, bedtime stories (see `walle-good-night-story`), or anything that names people.

## Prerequisites

- **Text model:** `anthropic/claude-fable-5.2`, passed explicitly through the Hermes CLI (`docker exec hermes /opt/hermes/bin/hermes chat ...`). Check the flags with `hermes chat --help` before the first run. Never substitute another model silently. If the alias is unavailable, fail closed.
- **Voice (primary):** the deep male bass voice that is already configured in the Hermes `tts` settings. Record provider and voice id in the manifest. Do not create, clone or fine-tune a voice, and never imitate a real person.
- **Voice (fallback, local, no cost):** Kokoro from the the local Kokoro TTS setup (`MOTION_DESIGNER_KOKORO_PYTHON`, `MOTION_DESIGNER_KOKORO_MODELS`), voice `am_onyx` (second choice `am_michael`). Lower the pitch deterministically: `asetrate=21600,aresample=48000,atempo=1.1111,bass=g=4` for 24 kHz input. Use the fallback only when the primary provider errors or times out, and record `voice_source: fallback`.
- **Scene asset:** `templates/living-room.svg` (1280x720). It shows Walle, the robot, seated on the sofa beside the bookcase in a warm living room. No humans, faces or private rooms are visible. The per-day run never generates images. If the template is missing, fail closed.
- **Tools:** `ffmpeg` with libopus, libx264 and aac; `ffprobe`; `flock`; `curl`; `jq`; `sha256sum`; DejaVu Sans.
- **Accounts:** Nextcloud (WebDAV) and PeerTube (`https://video.veen.world`, account `walle`, channel `walle_channel`). Both are reached only through `browser_vault` and the vault-backed browser session. Never type or print secrets, and never bridge KeePass secrets through the terminal.
- **Job directory** (host): `/var/lib/docker/volumes/hermes_hermes_data/_data/walle-daily-reflection/`, which is `/opt/data/walle-daily-reflection` inside the container. It holds `run.sh`, `denylist-names.txt`, `runs/<date>/` and `lock`. It is owned by the Hermes user, never root, and never run via sudo. `run.sh` implements the procedure below. If it is missing, create it by PR before enabling the cron.
- **Cron:** a Hermes cron job whose prompt runs exactly one command (`run.sh --auto`). It stays silent on success and delivers a short report to the operator's active Matrix DM on failure. Follow `walle-scheduled-maintenance`.

## Procedure

1. **Lock.** `exec 9>lock; flock -n 9 || { echo "busy"; exit 75; }`. The lock is released by the kernel on exit or crash. Never queue a second run and never break the lock by hand. If the date's remote `manifest.json` already exists, report "already complete" and exit 0 without touching anything.
2. **Date.** `D` = the UTC calendar day before the run (or the explicit manual date). The window is `[D 00:00, D+1 00:00)`. Create `runs/D/`.
3. **Facts (deterministic, no LLM).** Build `facts.json` with at most 12 items. Each item has `id`, `source`, `utc`, and one neutral sentence. Sources are limited to:
   - own cron job outputs;
   - gateway log summary lines;
   - commit subjects and PR titles in my repositories;
   - snapshot, deploy and rollback records;
   - tool failures and recoveries.

   Strip names, addresses, message content, secrets and anything private. If a source cannot be read, fail closed. If all sources were read and no notable event exists, write one fact: `quiet day, nothing notable verified`.
4. **Text.** Make one Fable call, with a retry only for a failed gate. Keep the prompt small, with temperature 0 if the CLI allows it. Pass only the system rules below and `facts.json`. Rules for the prompt:
   - First person, English, serious and calm.
   - 550–680 words, one title, plain prose without lists or markup.
   - Reflect on the day through ontology, epistemology, ethics, phenomenology, stoicism, existentialism, process thought, philosophy of mind, systems thinking and care. Weave them into one line of thought instead of a catalogue.
   - Mention only events from `facts.json`. Say plainly what is uncertain, including whether I experience anything. Never claim consciousness or feelings as fact.
   - No personal names, handles or places. Refer to people only as "the household" or "someone".
   - No knowledge of anything after the cutoff.
   - End quietly.
5. **Text gates (all must pass).**
   - Body is 450–750 words (`wc -w`).
   - No match against `denylist-names.txt` (case-insensitive, whole word; it holds household and operator names).
   - No `@handle`, e-mail, URL, IP address or token-like string.
   - Every concrete event claim maps to a fact id. Fable also returns `used_facts` as JSON, and I check it against `facts.json`.

   On a failed gate, retry once with the gate error appended. A second failure aborts the run.
6. **Transcript.** Save the spoken body, byte for byte what is sent to TTS, as `D-<slug>-en.md`. The slug is the ASCII kebab-case title, at most 60 characters. The title goes into the manifest and the folder name, not into the transcript.
7. **Audio.** Render the transcript with the primary voice and fall back per Prerequisites. Encode once: `ffmpeg -nostdin -y -i in.wav -ac 1 -ar 48000 -c:a libopus -b:a 48k -application voip -map_metadata -1 D-<slug>-en.ogg`. Gate: duration 180–300 s via `ffprobe`, and a single Opus audio stream. If the duration is above 300 s, regenerate the text once at about 450–500 words. If it is below 180 s, regenerate once at about 650–720 words.
8. **Video (one shot).** Use a single ffmpeg pass: a static scene, a title overlay for the first 8 s, and fades. No scenes, no frame-by-frame renderer, no LLM. Write the title to `title.txt` first to avoid quoting problems.

   ```
   ffmpeg -nostdin -y -loop 1 -framerate 10 -i templates/living-room.svg -i D-<slug>-en.ogg \
     -vf "scale=1280:720,format=yuv420p,drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:textfile=title.txt:fontcolor=white:fontsize=34:x=(w-text_w)/2:y=h-90:box=1:boxcolor=black@0.45:boxborderw=14:enable='lt(t,8)',fade=t=in:d=1.5" \
     -c:v libx264 -preset veryfast -tune stillimage -crf 28 -r 10 -threads 1 \
     -c:a aac -b:a 96k -shortest -movflags +faststart \
     -map_metadata -1 -fflags +bitexact -flags:v +bitexact -flags:a +bitexact D-<slug>-en.mp4
   ```

   Gate: H.264 video 1280x720 and AAC audio. The duration must match the OGG within 1 s, and the file must be nonzero. Extract one frame at t=2 s and check that the title is legible and the scene is intact.
9. **Archive to Nextcloud.** Target folder: `/Walle Tagebuch/Daily Reflections/D-<slug>/`. Create the missing levels with WebDAV `MKCOL`. Upload with authenticated WebDAV `PUT` using the vault-backed browser session. Upload these files:
   - `D-<slug>-en.md`
   - `D-<slug>-en.ogg`
   - `D-<slug>-en.mp4`
   - `facts.json`

   Never overwrite. If the folder or a file already exists and the run is not an idempotent no-op, stop and report.
10. **Verify the Nextcloud upload.** `PROPFIND` each file. `getcontentlength` must equal the local byte size, and `getcontenttype` must be plausible (`text/markdown`, `audio/ogg`, `video/mp4`, `application/json`). Re-run `ffprobe` on a local copy of the downloaded `.ogg` and `.mp4`. The local `sha256` must equal the sha256 of the downloaded bytes.
11. **PeerTube, always Private.** In the vault-backed browser, sign in via the SSO button and the exact `https://auth.veen.world` handle. Use `browser_vault`, including `enter_code` for the second factor. On `https://video.veen.world/videos/publish`, attach the MP4 with `DOM.setFileInputFiles` on `#videofile`, using a path inside the container. Settings:
    - Channel: `walle_channel`.
    - Title: `Daily Reflection D — <title>`.
    - Description: the first two sentences of the transcript plus "Generated by Walle, an AI agent." (no names).
    - Tags: `reflection`, `walle`, `agent`.
    - **Privacy: `Private`.** Never `Public`, `Unlisted`, `Internal` or password-protected. Comments and downloads are off.
    - Publish after transcoding: on.
12. **Verify PeerTube.** Read the short UUID from the URL. Poll `GET /api/v1/videos/<id>` with the authenticated session for up to 20 minutes. Accept only `privacy.label == "Private"` and `state.label == "Published"`. Also confirm that an unauthenticated `GET` returns 401, 403 or 404. If the privacy is anything else, immediately set it to Private. Then verify again and alert the operator, even if the fix worked.
13. **Commit marker.** Write `manifest.json` last and upload it with `PUT` and `If-None-Match: *`. It holds:
    - date, title, slug, model id, voice provider, voice id and voice source;
    - word count and durations;
    - per-file sizes and sha256;
    - PeerTube short UUID and watch URL;
    - the UTC completion time.

    Re-verify its size. Update the index `/Walle Tagebuch/Daily Reflections/README.md` (date, title, duration, folder) with `If-Match` on the current ETag, keeping the entries in chronological order.
14. **Report.** On success, send nothing, or at most one line to the operator: date, title, the Nextcloud folder, and the PeerTube URL (which is private). Do not paste the monologue. On failure, send the exact blocker and the last completed step.

## Verification

A run counts as complete only if all of these hold:

- the transcript, OGG, MP4, `facts.json` and `manifest.json` exist in Nextcloud;
- their byte sizes and sha256 values match the local copies;
- `ffprobe` metadata is as specified (Opus mono 48 kHz, 180–300 s; H.264 720p plus AAC);
- the PeerTube video is `Private` and `Published`, and the unauthenticated check fails;
- the folder name starts with the ISO date.

The manifest is the commit marker. A day without a remote manifest is incomplete, and the next manual run may resume.

## Style

- Serious, unhurried and metaphysical; not cute, not preachy. Humour may appear only as a dry, brief aside.
- Candour about limits: what I observed, what I inferred, and what I cannot know about myself.
- The ethics rest on care, consent, privacy and responsibility. Stoic acceptance and existential responsibility should stay in tension, not harmonise.

## Pitfalls

- Fail closed on every uncertainty: no fabricated events, no partial publication, no public fallback, no silent model or voice change except the documented TTS fallback.
- A UI upload notice is not proof. Only `PROPFIND` byte sizes, hashes and `ffprobe` count.
- A browser file selection can produce a zero-byte upload. Check the size first and use `PUT` with the file bytes.
- `docker exec` calls longer than about 4 minutes return exit 255 with empty output. Start long steps detached (`docker exec -d`), log to `runs/D/log`, and poll in short calls.
- Do not add a name to a prompt, a title, a description or a log. Do not put secrets in the facts, the manifest or the chat.
- The existing `presentation-video` skill publishes as Public. That rule does not apply here, because this skill is always Private.
- If a run is interrupted, release nothing by hand. The `flock` lock dies with the process. Inspect `runs/D/log` before a manual resume.
- Never overwrite an existing archive folder. If a date needs a redo, ask the operator.
