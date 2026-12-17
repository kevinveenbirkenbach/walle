---
name: whiteboard-brainstorm
description: Use when brainstorming with a person on a Nextcloud whiteboard. Chat stays the main channel; a script (scripts/wb.py) reads, diffs and renders the board so the agent spends few tokens.
---

# Whiteboard brainstorm (token-saving)

Order from Kevin (2026-12-17): chat is the main channel, the whiteboard supplements it. The board shows Mohamed's thoughts AND the current brainstorming state (topics, Walle's summary, open questions). Deterministic work lives in `scripts/wb.py` (this skill), never in the board and never hand-written as Excalidraw JSON. Reason: token saving. Never read the raw board JSON (can be MBs); only the printed diff.

## Board
`Unternehmenspräsentation Mohamed/Brainstorming Mohamed.whiteboard` in walle's Nextcloud (cloud.veen.world), shared federated (editable) with `mohamedramadan@cloud.infinito.nexus`. Sign-in and WebDAV: skill `nextcloud-files-and-sharing`. The session expires between calls; check `page_info()` first.

## Ownership
- Elements with id prefix `w_` are Walle's (title, status, legend, per-topic columns: Mohamed's notes in blue, Walle's summary in green, open questions in yellow). Rebuilt on every render.
- Everything else is Mohamed's (free area below the dashed line). Never edit or delete it; `merge()` keeps it as is.

## Loop (per round)
1. BEFORE changing: GET the board via WebDAV in the page (`wb.JS_GET`), `json.loads`, `snap_new = wb.snapshot(board)`, load `snap_old` from the workspace file `snap.json`, print `wb.diff_summary(snap_old, snap_new)`. Read only that text.
2. Update the `state` dict (workspace file `state.json`): add the new notes from the diff to the matching topic (`mohamed`), write a short `walle` summary, list `questions`. Only a few lines; the script does layout.
3. `board = wb.merge(board, state)`, set `window.__wb` to `json.dumps(board)`, PUT with `wb.JS_PUT`. Save `snap.json = wb.snapshot(board)`.
4. Reopen the file in the browser (`/apps/files/files/<fileid>?dir=...&openfile=true`), wait ~10 s, `capture_screenshot()`, copy to `/opt/data/cache/whiteboard/board-NN.png`.
5. Post in the chat: `MEDIA:<path>` plus 2-3 sentences of the current state. Ask Mohamed per skill `quick-choice-answers` (3 numbered options). Language per `group-language`.

## state dict
`{"title", "stand", "phase", "topics": [{"name", "mohamed": [..], "walle": "..", "questions": [..]}]}`

## Explain to Mohamed (plain words)
Blue = yours, green = Walle's order, yellow = I need an answer. Write anything below the dashed line; I read it before every change and answer in the chat first. He does not need to learn the tool.

## Pitfalls
- Text in a box is clipped without manual line breaks; `wb._wrap` handles it.
- `vision_analyze` needs the PNG under `/opt/data/cache/...` (copy from the harness tmp path).
- A reload after `goto_url` can time out; navigate again, then re-login if the page is auth.veen.world.
- Live co-editing over a federated share is untested; if it fails, give Mohamed his own copy.
