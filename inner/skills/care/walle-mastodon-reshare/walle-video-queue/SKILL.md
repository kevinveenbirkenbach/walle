---
name: walle-video-queue
description: Use when a video is to be rendered, uploaded or released. Queue.
---

# The video queue

`scripts/video_queue.py` decides what is rendered where, checks every film, and leads it from private to public. It needs no model. State and files lie in `/opt/data/private/podcast/video-queue`, readable by you alone. Never edit `queue.json` by hand.

How a film is drawn, spoken and cut stays in `walle-podcast-make` and `presentation-video`. The daily numbers of the podcast stay in `podcast_desk.py`; the queue asks it and writes public episodes into it.

## Two jobs without a person

| Job | Runs | Does |
| --- | --- | --- |
| `video_queue.py tick` | every 5 minutes, `--no-agent`, to the operator | starts, checks, reports, notes what became public, posts the gallery |
| `video_queue.py next` | every 15 minutes, with an agent that has the browser | prints **one** step that needs a signed-in page or judgement, else `{"wakeAgent": false}` |

Hermes starts a script without arguments, so a small file of your own in its `scripts` folder names the command. Its output reaches the operator, or the agent, as it is.

`tick` prints nothing when there is nothing to tell, and each event only once. The render itself runs detached: when it ends or fails, the same process starts the next one at once. A lock that only a living render holds keeps the place on the Pi single; after a crash or a restart the next `tick` starts the film again, three times at most.

## Continue after a render

Use the public [director](https://github.com/wallededomo/director) workflow to decide the next step. `python3 -m studio.handoff PATH_TO_STATE_JSON` returns a JSON action, not a shell command. The private `movies` repository specifies the scenes and how to assemble them. Search its scene database before every render: reuse a clip, else adapt a similar scene, else write a new one. Record the result after every render. After every change of sound or timing make a new plan and order all missing ranges at once, because nothing else asks for them. Walle runs the queue locally. Never send raw private inputs or live state to a repository, CI or a worker.

For status only, run `python3 -B /opt/data/scripts/film-handoff.py --peek` inside Hermes and compare with `$Q show` (see Commands). Reserve the invocation without arguments for the scheduler. Do not run `tick`, `next` or a retry to inspect progress.

1. Match the result to the order, cut and expected frame range. If `FERTIG` arrives before the payload, leave the order pending. Recheck the same folder on the next pass. Do not consume the marker, mark the job failed or resend the order. Verify the complete file list and `SHA256SUMS` against the bytes before accepting them. Stop on a mismatch.
2. For approved work, continue without a reminder. Reuse verified pieces, assemble them locally with the matching sound and check the whole cut against the planned duration and picture cues. Record its digest and the next unfinished step. Resume there after interruption, not at rendering. Stop at any review or release gate. Neither a marker nor a JSON action authorizes upload, replacement or publication.
3. Propagate failures through every pipeline. In Bash use `set -o pipefail` and check the pipeline status before moving temporary output into place or writing a success marker. A successful `tee` cannot prove the renderer succeeded. Preserve diagnostics and return a nonzero status on failure, not an idle response.
4. If progress stops, compare two samples of the log, completed frames and output size. Check the actual worker, lock holder and late deliveries. Never duplicate a live claim. Once the worker is confirmed gone, fix the cause and let the queue resume from the last verified piece. Use `$Q retry NAME` only for a failed job after reconciling ownership. Verify new progress with `$Q show` and the output. Report persistent stalls instead of looping.

## Order and places

1. `operator`: episodes with the operator. 2. `new`: other new films. 3. `upgrade`: better versions of public films. Within a rank a topical film goes first, then the older entry.

There are two places, and both work at the same time: `pi` renders whole films with sound, `station` is the film station of Robots and makes pictures without sound. Each has one job at a time. A job belongs to one place, so nothing is rendered twice. Send the station only pictures: no recordings, no private rooms, no names. Shots with the figure of the operator may go to the station when it runs on his own machine and he allowed it, else they stay on the Pi. They never go to GitHub or another service. Order them separately.

`needs-assets → ready → assigned → running → rendered → verified → uploaded-private → scheduled → public`, or `failed`

- `assigned` is a packed order, not a running one. `submitted` means that it lies in the cloud with its mark `FERTIG`. `running` needs evidence. Only the checked result proves the work.
- When Robots gives no result within three times the expected minutes, at least an hour, the operator gets one line. The order is not sent again by itself.

## Rules the program enforces

- No render before every file in `needs`, the sound, and figure and voice of each agent in `agents` are there. Each agent keeps the figure and voice of `agenten/identities.json`, and no voice is given twice.
- On the Pi one heavy program at a time and 2,000 MB of free memory. A `piper` that only waits, as in a voice service, does not count.
- The name of a job is made of small letters, digits and hyphens. The title of an uploaded film does not change any more.
- When the release moment of an upload passed before the film is there, the upload starts again with a new day from `sheet`.
- No upload without a check of the whole file, title, language, day, consent, description, captions and cover. A changed file, a title that exists or a wrong episode number stops it.
- Every film is uploaded as private. PeerTube makes it public itself on its day, one a day at 16:00 in Berlin, two when more than 14 wait, a topical one an hour after its upload.
- A gate is a condition in words before `render`, `upload` or `public`. It opens only with evidence. Put the terms of a guest and of third persons there: a general yes of the operator does not replace them.

## A release ends on Mastodon

A public film of the podcast is only half a release. Do these steps in the same run, also when you published by hand or through the API instead of the queue, and report the release as done only after the last one:

1. Check without a login that the film is public, whole and has the right length.
2. Post the Pixelfed gallery with `gallery.post`: cards checked against the final cut, alt texts, the film's address, the handles of the people named, at most 500 characters. It returns the earlier post when the film has a gallery already.
3. Boost the gallery, then the PeerTube original, once each on Mastodon. Never upload a copy. A gallery of this series that arrives there as unlisted is boosted by hand, because the hourly job skips it.
4. Read Walle's Mastodon profile back and find both boosts.
5. Give the operator the links to film, gallery and profile.

Do not leave steps 2 to 4 to `tick`: it waits for the date in the queue, so a film published earlier by hand stays without its gallery.

## Commands

```sh
Q="python3 -B /opt/data/skills/charter/care/walle-mastodon-reshare/walle-video-queue/scripts/video_queue.py"
$Q show
$Q add NAME < job.json
$Q set NAME < changes.json
$Q gate NAME 'TEXT OF THE CONDITION' 'WHO AGREED, WHERE, WHEN'
$Q retry NAME
$Q drop NAME
$Q letter TOPIC HOURS < letter.md
$Q deliver NAME FILE 'TEXT FOR THE OPERATOR'
```

Words of people go between single quotes, as above. Write `’` for every `'` in them, also in the conditions of a job, so the shell runs nothing that somebody said.

A job is a JSON object with the fields of `BLANK` in `scripts/board.py`. The important ones:

| Field | Meaning |
| --- | --- |
| `rank`, `place`, `kind` | see above; `kind` is `film` or `piece`, a clip for another film |
| `command`, `folder`, `output`, `sound`, `minutes` | program with its arguments, where it runs, what it makes, the sound it must be as long as, the expected time. Without `command` the finished file is only checked |
| `needs`, `agents`, `gates` | files, agents, and `{"gate": "public", "text": "..."}` |
| `source`, `picture` | for the station: folder with the page, and `seite`, `erstes_bild`, `letztes_bild`, `bilder_pro_sekunde`, `breite`, `hoehe` |
| `title`, `language`, `recorded`, `guest`, `channel`, `consent`, `description`, `captions`, `cover`, `tags` | for the upload; description, captions and cover are paths |
| `cards`, `caption` | pictures `{"file", "alt"}` and text file for Pixelfed |
| `replaces` | address of the public video that gets this film |

A render command must keep finished pieces and go on after a break, must write its output only when it is whole, and must end with an error when it fails. Read `references/rendering.md` before you write one.

## PeerTube over the API

Always take the API first, for PeerTube and for every other service that has one. A browser session is only the way out when the API or its sign-in fails.

```sh
T="python3 -B /opt/data/skills/charter/care/walle-mastodon-reshare/walle-video-queue/peertube/tube.py"
$T upload NAME
$T schedule NAME
$T publish NAME
$T replace NAME
$T papers NAME
```

| Command | Does |
| --- | --- |
| `upload` | sends the checked film as private, with cover and captions. It gets its day at once, unless a gate is closed or it is topical |
| `schedule` | gives a private video the day from the board |
| `publish` | makes an uploaded video public now. Only on an order of the operator, else `schedule` |
| `replace` | puts the film with description, captions and cover under the address in `replaces`. Everybody sees it at once and the old file is gone, so it needs an order and open `upload` and `public` gates |
| `papers` | sends description, captions and cover again, after you corrected them |

- Each command asks the board first, signs in, works, reads the result back and notes it on the board. Run no `mark` after it.
- Give the terminal a timeout of 600 seconds. `UNFINISHED` means: run the same command again. A film goes on where it stopped.
- It signs in with the vault entry `Wall-E` through `walle-mastodon-login` and `walle-matrix-login`, stores no key and ends its access afterwards.
- `FAIL` from the sign-in: do not try again and again, a locked account is a decision of the operator. Tell him.

## The steps of `next`

`UPLOAD`, `SCHEDULE` and `REPLACE` are commands of `tube.py` and need no browser. Run the steps with a `_page` function in `browser_exec`, with paths below the folder of the queue. Use its default session, because `browser_vault` signs in only there. When another run uses that session, end and leave the step for the next time; never reload it. Put `browser/` of this skill on `sys.path`; `js` is the helper of that tool. Sign in as `nextcloud-files-and-sharing` and `walle-podcast-make` say. A call ends itself after about 75 seconds, because Hermes closes the browser soon after. `Unfinished` means: run the same call again at once, it goes on where it stopped. Do only the step that was printed, and run its `mark` only after the function returned.

| Step | Function |
| --- | --- |
| `LETTER` | `cloud_page.send_letter(js, path)`. A letter in the mailbox is not read yet |
| `SEND` | `cloud_page.send_order(js, path)` |
| `FETCH` | `cloud_page.fetch_result(js, path)`: `fetched`, `failed` or `pending`, no `mark` |
| `PREVIEW`, `DELIVER` | `cloud_page.preview(js, path)` gives the link. Only the operator can open it |
| `UPLOAD` | look at the samples, then `$T upload NAME`. Only when the API fails: `peertube_page.upload(js, sheet, kept, 80)` with the answer of `sheet NAME`, `uploads/NAME.json` and the seconds one call may send, again until it returns the values for `mark NAME uploaded` |
| `SCHEDULE` | `$T schedule NAME`. Only when the API fails: `peertube_page.schedule(js, uuid, moment)`, then `mark NAME scheduled MOMENT` |
| `REPLACE` | look at the samples, then `$T replace NAME`. Only when the API fails: `peertube-replace-file.md` of `presentation-video`, then `mark NAME replaced URL` |
| `PAPERS` | write the missing texts, check them with `private_words.py`, look at the cover |
| `BOOST` | boost the unlisted gallery by hand, for this series only |

A step that stays undone comes back after 30 minutes, then later and later. After five times the operator is told.

A message of Robots is not signed. The program notes that he named an order or a letter, and never takes his word for a result.

## What stays with you

Interview, cut, drawings and texts, the look at a finished picture, the choice of a voice, prices and credits, and every yes of a guest. The program cannot judge them.
