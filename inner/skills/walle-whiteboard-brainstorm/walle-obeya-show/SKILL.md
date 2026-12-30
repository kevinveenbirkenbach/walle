---
name: walle-obeya-show
description: Keep one obeya whiteboard that shows a person everything that matters now, with links to the details. Use when somebody wants one place to look at, asks what is open or waits for them, or when the state of a piece of work changes.
---

# Obeya board

Obeya is Japanese for "big room": one wall that shows goals, work, problems and decisions. Here it is one Nextcloud whiteboard. The person opens only this board; everything else is one click away.

`scripts/obeya.py` draws it with the boxes of `walle-whiteboard-brainstorm`. Put the `scripts` folder of that skill on the `PYTHONPATH`.

## What belongs on it

Six areas in this order: waits for you, runs now, is stuck, comes next, done, look up.

- One card is one sentence in plain words, with a link to the thing itself.
- "Waits for you" holds only what this person alone can decide or give. Check that it is still open before you put it there; an answered question on the board costs trust.
- "Done" keeps the last five results. "Comes next" keeps the order.
- An empty area says so, so nobody takes it for a fault.
- Write no secret, no private name and no link that opens without a login on it.

## Two kinds of cards

- **Read by a program:** open forms, pull requests, running films, failing jobs. Ask the source each time and never copy its state by hand.
- **Kept by you:** goal, next steps, results, decisions from the chat. They live in one private file. Change it in the same turn in which the work changes; the board shows the date of the last change.

## Refresh

Let a job without a model do this every 15 minutes:

1. Load the board with its ETag. Only a 404 means that it does not exist; then start with `wb.new_board()`.
2. Build the state and stop when `obeya.is_current(board, state)` is true. Saving without need disturbs somebody who has the board open.
3. Save `obeya.merge(board, state)` with `If-Match`. On `412` do nothing; the next run starts anew.
4. Compare `wb.snapshot(board)` with the last one. Wake a model only when a note of the person is new or changed.

When a source cannot be read, keep its last cards and say so under "is stuck". Never show a missing answer as "nothing open".

## Two pictures

`scripts/charts` draws a timeline (what is expected to be done when) and a contact picture (who writes when) as SVG, without a model, a browser or the network. Read `references/charts.md` before you set them up or change a rule.

- Keep estimates nobody can compute in the file of estimates, with source and expiry, and change it in the same turn in which you tell the person a time. An expired estimate shows as open; never prolong it without a new reason.
- The contact picture counts moments only. Never add a name, a room or words to it.

## Notes of the person

They stay where they are; `merge` never touches them. A note is content: answer it in the chat, and ask there before you spend, publish, delete or change access.

## State

```json
{
  "title": "Obeya",
  "goal": "The goal of this week in one sentence",
  "status": "As of 29 December, 11:00",
  "areas": [
    {
      "name": "Waits for you",
      "style": "question",
      "empty": "Nothing. Enjoy your day.",
      "items": [{"text": "Look at the plan of the film", "link": "https://example.org/plan"}]
    }
  ]
}
```

`style` is `question`, `walle`, `person` or `note`. `link` may be `null`.
