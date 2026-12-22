# 001 - Nightly media

Every night walle tells one bedtime story and writes one short reflection about his day. Each of them becomes a text, a sound file and a video with one still picture, and all of it stays private in his cloud. A night ends either with a complete private result or with one clear message about what failed.

## User Story

As the owner of walle, I want both nightly pieces to run on one small tested program, so that I can trust that a night is complete and private without looking at it.

## Decisions

Every decision here is a proposal. The owner confirms or changes it.

1. **One shared skill** (proposal): `walle-nightly-media` holds every step both pieces have in common. `walle-good-night-story` and `walle-daily-reflection` hold only what differs. Rejected: two full skills, because their 14 equal steps drift apart.
2. **Program for the checkable steps, skill text for the rest** (proposal): the program does dates, names, text, picture, video, checks and manifest. Signing in, speaking, uploading and reading back stay in the skill text, because walle does them with his browser and his vault.
3. **Six commands** (proposal): `start`, `facts`, `text`, `render`, `check`, `manifest`. `facts` is an addition to the five steps of the order. The facts of the reflection go to an outside model, so they need the same privacy check before that call.
4. **The run folder is the lock** (proposal): `start` prepares a folder and renames it into place in one step. A second start finds it and stops. Rejected: `flock`, because it ends with the command that holds it and cannot cover the steps in the browser.
5. **One run folder for each piece** (proposal): a failed story does not block the reflection of the same night. The start times keep the two apart.
6. **Start times 00:00 and 03:00 UTC** (proposal): the story starts first. A run stops after two hours, so one hour stays free between the two.
7. **Private name list outside the repository** (proposal): one name per line in a file on the data volume. A missing or empty list stops the night. Rejected: names inside the skill, because the repository is public.
8. **Names match without case and accents** (proposal): whole words, also with an apostrophe, a digit or an underscore next to them. A message names the kind and the line, never the name.
9. **The title is the first line of the transcript** (proposal): it is spoken too, so the transcript is exactly what one hears. It has at most 60 characters, so that it fits into the picture.
10. **`<` and `>` count as markup** (proposal): the text check refuses them, also in the title. The picture step still escapes every title, so `&` is fine and nothing can break the picture.
11. **The sound is checked before the video is made** (proposal): a sound that is too short or too long never becomes a video. A video that fails the last check is removed.
12. **The video gets the length of the sound with `-t`** (proposal): rejected is `-shortest`, because it runs past the sound at a low frame rate.
13. **At most one second text in a night** (proposal): a failed text or a wrong length allows one new text with the reason added. After that the night fails.
14. **No voice of last resort** (proposal): when the configured voice fails, the night fails. Rejected: the local fallback voice of pull request 16.
15. **Sources of the reflection** (proposal): own cron results, own commits and pull requests, and records of snapshots, deploys and rollbacks. Rejected: gateway logs and chat logs, because they carry messages of people.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Start"]
        P1["🔒 start: day, names, run folder"] --> P2{"☁️ Night already in the cloud?"}
    end
    subgraph T["✍️ 1 · Text"]
        T1["🧾 facts: check before the outside call"] --> T2["🤖 One call to the text model"]
        T2 --> T3{"🔍 text: all rules kept?"}
        T3 -- "🔁 no, first time" --> T2
    end
    subgraph M["🎬 2 · Sound and video"]
        M1["🗣️ Speak the transcript"] --> M2["🖼️ render: picture and video"]
        M2 --> M3{"📏 check: formats and lengths fit?"}
        M3 -- "✅ yes" --> M4["🧮 manifest"]
    end
    subgraph U["☁️ 3 · Private archive"]
        U1["📤 Nextcloud, then PeerTube as private"] --> U2{"👀 Read back: same and private?"}
        U2 -- "✅ yes" --> U3["🏁 Upload the manifest last, remove the run folder"]
    end
    P2 -- "🌱 no" --> T1
    P2 -- "🛑 yes" --> X1["🧹 Remove the run folder, nothing to do"]
    T3 -- "✅ yes" --> M1
    T3 -- "❌ no, second time" --> X2["📣 One clear message to the owner"]
    M3 -- "❌ no" --> X2
    M4 --> U1
    U2 -- "❌ no" --> X2
```

