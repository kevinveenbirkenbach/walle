# 001 - Nightly media

Every night walle tells one bedtime story and writes one short reflection about his day. Each of them becomes a text, a sound file and a video with one still picture, and all of it stays private in his cloud. A night ends either with a complete private result or with one clear message about what failed.

## User Story

As the owner of walle, I want both nightly pieces to run on one small tested program, so that I can trust that a night is complete and private without looking at it.

## Decisions

Every decision here was a proposal. The owner confirmed all of them on 2026-12-22. Two changed after that: the order of the text models (22), which the owner picked anew the same evening, and the place of the name list (7), because a second list would be forgotten.

1. **One shared skill** (confirmed): `walle-media-render` holds every step both pieces have in common. `walle-story-tell` and `walle-day-reflect` hold only what differs and lie in its folder, and all three in `inner/skills/home`, because a folder of the project has at most 12 entries. Rejected: two full skills, because their 14 equal steps drift apart.
2. **Program for the checkable steps, skill text for the rest** (confirmed): the program does dates, names, text, picture, video, checks and manifest. Signing in, speaking, uploading and reading back stay in the skill text, because walle does them with his browser and his vault.
3. **Seven commands** (confirmed): `start`, `prompt`, `text`, `render`, `check`, `manifest`, `clear`. Two are an addition to the five steps of the order. `prompt` checks everything that goes to the outside model before the call, the facts of the reflection included. `clear` removes a run folder and nothing else, because a cron job of Hermes may not run `rm -r`.
4. **The run folder is the lock** (confirmed): `start` prepares a folder and renames it into place in one step. A second start finds it and stops. Rejected: `flock`, because it ends with the command that holds it and cannot cover the steps in the browser.
5. **One run folder for each piece** (confirmed): a failed story does not block the reflection of the same night. The start times keep the two apart.
6. **Start times 00:00 and 03:00 UTC** (confirmed): the story starts first. A run stops after two hours, so one hour stays free between the two. A run folder older than two hours belongs to nobody and may be cleared.
7. **One private list outside the repository** (confirmed, its place is new): the list of the skill `walle-name-protect` counts here too, so a person who leaves it is out of both at once. It lies on the data volume, because the program sees nothing else, and the guard in the box reaches it through a link. One entry per line. A missing or empty list stops the night. Mail addresses and phone numbers in it need no search of their own, because the text check refuses every one. Rejected: names inside the skill, because the repository is public; a second list for the nights, because it would be forgotten.
8. **Names match without case and accents** (confirmed): whole words, also with an apostrophe, a digit or an underscore next to them. A line of the list with a comma, a bracket or another sign that separates names stops the night, because it would protect nobody. A message names the kind and the line, never the name. Phone numbers in their usual forms, invisible characters and words of 200 characters or more are refused too, in addition to the order. Dates, times, sizes and Git commits are no phone numbers.
9. **The title is the first line of the transcript** (confirmed): it is spoken too, so the transcript is exactly what one hears. It has at most 60 characters, so that it fits into the picture.
10. **`<` and `>` count as markup** (confirmed): the text check refuses them, also in the title. The picture step still escapes every title, so `&` is fine and nothing can break the picture.
11. **The sound is checked before the video is made** (confirmed): a sound that is too short or too long never becomes a video. A video that fails the last check is removed. The steps `text` and `render` record the sha256 of what they checked or made. `check` and `manifest` compare it, so a result that was changed after its step never gets a manifest. Both also look for private data in the facts of the reflection, and refuse every file next to the results that does not belong to the night.
12. **The video gets the length of the sound with `-t`** (confirmed): it is exact whatever the version of ffmpeg does. Rejected: `-shortest`, because its end depends on the version. With ffmpeg 6.1.1 it ended on time in every trial, so the reported seconds past the sound are not confirmed.
13. **At most one second text in a night** (confirmed): a failed text or a wrong length allows one new text with the reason added. After that the night fails.
14. **No voice of last resort** (confirmed): when the configured voice fails, the night fails. Rejected: the local fallback voice of pull request 16.
15. **Sources of the reflection** (confirmed): own cron results with their failures, own commits and pull requests, and records of snapshots, deploys and rollbacks. Rejected: gateway logs and chat logs, because they carry messages of people.
16. **More days until a story seed repeats** (confirmed): object and theme are picked apart from each other, so a pair comes back after 64 nights. Rejected: the picks of pull request 15, because they repeat every eighth night.
17. **No server address in the skills** (confirmed): the address of the PeerTube server holds a family name, so it lives in a file on the data volume, next to the name list.
18. **The call to the outside model carries only the prompt** (confirmed): the charter, the memory and the tools of walle stay out of it with `--ignore-rules -t todo`. It runs in the scratch folder, because in a project folder Hermes adds the Git history.
19. **A public link stops the night, a share with a person does not** (confirmed): the owner may read the diary through a share.
20. **The manifest holds the day, the title, sizes and sha256** (confirmed): the length and the address of the video go into the list of all nights, `README.md` in the target folder. The text model that was asked stands there too. Rejected: the voice in the manifest, because it is fixed.
21. **Word and second ranges as in pull requests 15 and 16** (confirmed): 850 to 1300 words and 420 to 600 seconds for the story, 450 to 750 words and 180 to 300 seconds for the reflection. The prompt asks for 1,000 to 1,200 and for 550 to 650 words. With 133 to 142 spoken words per minute every text of that length fits at the first try, together with a title of up to 12 words. A slower or faster voice may need the second text of the night.
22. **Order of the text models** (picked by the owner): Opus, then Astra, then the rest. Fable is out. The next one is asked when one does not answer. Astra runs through Codex with the subscription of the owner, the others run through LiteLLM. So every call names its provider. This replaces the rule of the order that no other model may write the text. The voice still has no replacement.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Start"]
        P1{"🔒 start: day over, names there, no open run?"} -- "✅ yes" --> P2{"☁️ Night already in the cloud?"}
    end
    subgraph T["✍️ 1 · Text"]
        T1{"🧾 prompt: nothing private in it?"} -- "✅ yes" --> T2{"🤖 Opus, Astra, then the rest: one answers?"}
        T1 -- "✏️ no, first time" --> T1
        T2 -- "✅ yes" --> T3{"🔍 text: all rules kept?"}
        T3 -- "🔁 no, first time" --> T1
    end
    subgraph M["🎬 2 · Sound and video"]
        M1["🗣️ Speak the transcript"] --> M2{"🖼️ render: sound fits, video made?"}
        M2 -- "✅ yes" --> M3{"📏 check: formats and lengths fit?"}
        M3 -- "✅ yes" --> M4{"🧮 manifest: still the same?"}
    end
    subgraph U["☁️ 3 · Private archive"]
        U0{"🔗 No public link on the folder?"} -- "✅ none" --> U1["📤 Nextcloud, then PeerTube as private"]
        U1 --> U2{"👀 Read back: same and private?"}
        U2 -- "✅ yes" --> U3["🏁 Upload the manifest last, clear the run folder"]
    end
    P2 -- "🌱 no" --> T1
    P2 -- "🧩 partly" --> X2
    P2 -- "🛑 yes, complete" --> X1["🧹 Clear the run folder, nothing to do"]
    P1 -- "❌ no" --> X2["📣 One clear message to the owner"]
    T1 -- "❌ no, second time" --> X2
    T2 -- "❌ no, none" --> X2
    T3 -- "✅ yes" --> M1
    T3 -- "❌ no, second time" --> X2
    M2 -- "🔁 wrong length, first time" --> T1
    M2 -- "❌ no" --> X2
    M3 -- "❌ no" --> X2
    M4 -- "✅ yes" --> U0
    M4 -- "❌ no" --> X2
    U0 -- "❌ one found" --> X2
    U2 -- "❌ no" --> X2
```

## Acceptance Criteria

### Start

- [x] A day that is not over in UTC, or not written as YYYY-MM-DD, stops with 1 (`test_start.py`).
- [x] A missing or empty name list stops with 1, names the file and leaves no run folder (`test_start.py`).
- [x] A second start stops with 1, tells the age of the open run and the command that clears it, and changes nothing (`test_start.py`).
- [x] A second start at the same moment never gets the run of the first (`test_start.py`).
- [x] `clear` removes a run folder and refuses every other path (`test_start.py`).
- [x] What a stopped `clear` or `start` left behind is removed by the next one (`test_start.py`).
- [x] A line of the name list that is not one name stops with 1 and is told by its number, at once and however long it is (`test_start.py`).
- [x] Mail addresses and phone numbers in the list do not stop the night, and a name next to a number still counts (`test_start.py`, `test_text.py`).

### Text

- [x] A listed name stops the text in any case, with or without accents, in the title and in the body, and the message holds the line but not the name (`test_text.py`).
- [x] Markdown, a handle, a mail address, a web address, an IP address, a phone number in a usual form or a token-like string stops the text and its line is named (`test_text.py`).
- [x] The usual ways to write a phone number are found, and dates, times, sizes and Git commits are none (`test_phone.py`).
- [x] A number of words outside the range stops the text (`test_text.py`).
- [x] A notice of Hermes above the title never becomes a part of the piece (`test_text.py`).
- [x] A prompt with a listed name or private data is refused before the outside call (`test_text.py`).

### Picture, sound and video

- [x] Each scene shows itself, and a title with `&` and `<` changes nothing but the title (`test_media.py`).
- [x] A sound that is too short, too long or not mono Opus with 48 kHz leaves no video behind (`test_media.py`).
- [x] The video is H.264 with 1280x720 and AAC, and differs from the sound by at most one second (`test_media.py`).
- [x] The manifest holds size and sha256 of every result, and a text, sound, picture or video changed after its step gets none (`test_media.py`).
- [x] Facts that hold a listed name or private data get no manifest (`test_media.py`).
- [x] A file that is no result of the night stops the check, and the message does not repeat its name (`test_media.py`).

### Skills

- [x] The headers of the three skills are strict YAML, and every command in them is one the program understands (`test_skills.py`).
- [x] The two pieces have their own run folder, and more than two hours lie between their start times (`test_skills.py`).
- [x] The set-up can ask each text model before the first run folder exists (`test_skills.py`).
- [x] A text of the asked length, with its title, fits into the range of seconds at 133 to 142 words per minute (`test_skills.py`).

### Live night

- [ ] Hermes reaches Astra through Codex with the subscription of the owner.
- [ ] LiteLLM knows Opus and has a key for it.
- [ ] The guard in the box and the program in the container read the same private list.
- [ ] Each text model answers with plain text that begins with the title.
- [ ] When a text model does not answer, the next one writes the text of the same night.
- [ ] A cron job may run every command of the skills, and its message reaches the owner over Matrix.
- [ ] The configured voice reads each piece to its last word and within its range of seconds.
- [ ] ffmpeg in the container of walle draws the title with a readable font.
- [ ] Every file read back from Nextcloud has the size and sha256 of the manifest.
- [ ] PeerTube reports the video as private and published, and answers 401, 403 or 404 without a sign-in.

### Tests

- Unit: `tests/skills/nightly_media/test_text.py`, `test_start.py` and the format and template cases of `test_media.py`.
- Integration: the cases of `test_media.py` that run a night with real ffmpeg and a test tone. They are skipped where ffmpeg is missing.
- E2E: n/a: signing in, speaking and uploading need the browser, the vault and the voice of walle, so the list under "Live night" is checked by hand.
