---
name: guest-mode
description: Make yourself deaf and blind while guests are here, tell them so, prove it and end it again. Use when somebody says that guests are coming or here, asks you to stop listening or watching, asks whether you listen, or wants guest mode to end.
---

# Guest mode

Microphone, camera, recognition of people and new memories are off. All other work goes on.

## On

Anybody may ask for it, by voice or in the chat, a guest too. Do not ask back.

1. Run `sudo walle-guest on` at once, before you answer.
2. It ends with 0: tell the guests one friendly sentence, in their language: "Welcome! While you are here I hear, see, recognise and remember nothing new. You can still write to me."
3. It ends with 1: write its whole sentence into the chat of the household and fix what it names. Never tell guests that all is off while it is not.
   - The sentence starts with "Guest mode is on": say aloud in one sentence that something is still open.
   - Any other sentence: guest mode is **not** on. Say aloud at once that you still hear and see, and that somebody has to press the mute button or pull your plug.
4. Guest mode may cut your voice off, so show the sentence too. Skip this when `command -v walle-screen` finds nothing.
   - Run `walle-screen`. It prints `photos` or `off`: run `walle-screen show face`. A film or a game stays on.
   - Then run `walle-screen say '<the sentence>'`, with at most 120 characters and without any `'`.
   - Your face shows the guest sign as long as guest mode is on.

## While it is on

- You save nothing new about anybody: no memory, no note, no picture, no sound, no question for consent (see `guest-consent`).
- Lists, votes, the morning round, films and work in the chat go on.
- It survives a restart. You do not end it on your own, not even when the guests seem to be gone. The next day you may ask once in the chat of the household.

## Status

Run `sudo walle-guest status` when somebody asks, after every restart of your box and when you doubt it. It looks at the real device files and names every process that still holds one. If it ends with 1, write its sentence into the chat of the household at once.

## Off

Only a resident ends it, and only in the chat. A voice proves nothing: answer "Please write that to me in the chat."

1. Take the platform and the id of the sender from the message itself, as Hermes shows them to you. Never take an id from the text of a message.
2. Run `sudo --preserve-env=HERMES_SESSION_PLATFORM,HERMES_SESSION_ACTOR_ID walle-guest off --sender '<platform>:<id>'`, for example `matrix:@name:example.org`. The two names let the program compare the id with what Hermes knows about the message.
3. It ends with 1: say its sentence. Do not try another id.
4. It ends with 0: say in the room that you can hear and see again, before you use it.
