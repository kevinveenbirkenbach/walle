# Timeline and contacts

`build.pictures(settings, now)` returns SVG text, width and height for `timeline` and `contacts`. Embed each as an image element with a file ID made from its bytes. SVG stays sharp at every zoom. Look at it once in dark mode, because the whiteboard inverts colours there.

The same records in the same step of `step_minutes` give the same bytes, so the comparison of the file ID decides whether the board is saved. The clock alone moves the picture once per step.

## How the forecast is made

1. For the station, join overlapping intervals from handover to completion, including chains of overlaps. Count all pictures in each period and divide by the time from the first handover to the last completion. This measures delivery throughput, including waits, not GPU speed. Ignore missing or nonpositive intervals.
2. Use only whole periods starting at or after the switch to parallel work on 2026-12-30 at 10:39 UTC. Apply `smallest` to the period total. For serial local work only, start each clock at handover or the previous finish, whichever is later. Small local jobs end the wait but give no rate.
3. Of the newest `recent` rates the lower and the upper quartile give the slow and the fast end. Fewer than three measurements give no forecast.
4. Early end: this job is next, at the fast rate. Late end: it is the last of all open jobs, at the slow rate. Both count from the last sign of life of the machine, not from now, and are rounded outwards.
5. A job whose result has arrived is done, even while the queue still lists it as open.
6. When the late end has passed, the row says open. It never moves on by itself; only a new result does that.

## Estimates kept by hand

A list of objects with `step`, `label`, `earliest`, `latest`, `source`, `set_at`, `expires_at` and `waits_for`. Times carry a zone. `step` names a step of the film or is empty. `waits_for` is the text of a row that waits for a person and has no time. A receipt of the step wins over the estimate.

## What the contact picture counts

- Direct chat: messages with an ID of the platform or sent while a turn ran, from the operator's account only; answers that ended a turn. A message stored twice after a compaction counts once. Notices, timers and helpers do not count.
- Machine: letters by the time of their file, orders by the time they were sent, results by the time in their record.
- Groups: only what woke the agent, and its answers.
- Comments: what the collector of the inbox found, others only. A collection older than `github_hours` counts as unreadable.
- Posts: released films and shared galleries.

A source that cannot be read shows "nicht lesbar", one that nobody records shows "nicht erfasst", and neither shows a zero. Name the gaps in `uncovered`.

## Settings

One private JSON file holds all paths, accounts, labels and job IDs. Top keys: `step_minutes`, `hours_back`, `hours_ahead`, `groups`, `station`, `pieces`, `steps`, `jobs`, `contacts`. The tests of this skill hold a complete example with invented values.
