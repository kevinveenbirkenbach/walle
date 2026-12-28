# 023 - Voice messages become text faster, and only with a yes

When the owner sends walle a voice message in the chat, a small program at home writes down the words. On the little computer that takes many minutes. A service on the internet does it in seconds, but then a voice leaves the house. After this work the owner decides that anew for each recording: without a clear yes everything stays at home.

## User Story

As the owner I want a quick answer to a voice message when I am in a hurry, so that I do not wait a quarter of an hour.
As the same person I want to be asked before a recording of my voice leaves the house, so that it never happens by accident.
As somebody who visits I want that the microphone in the room never sends its sound to this service, and that the owner is reminded to say no when I can be heard in a voice message.

## Decisions of the owner

1. The service on the internet (OpenRouter) is allowed only for the owner's own voice messages in the chat, and **only after an explicit approval** (25 December 2026, decision eca976913dbd992e).
2. The microphone in the room never uses it (same decision). What else holds for that microphone stands in [002](../002-voice.md).

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | What does "explicit approval" mean? | One yes for exactly one recording. The next recording is asked for again | This is the strictest reading. A yes that lasts would be forgotten. |
| 2 | Who checks the yes? | A program, not the AI model: a new, unedited reply to the question of exactly this recording, from the owner's own chat account, with the word "ja" or "yes" | A model can be talked into something. A comparison cannot. |
| 3 | How long is a question open? | Until the text from home is ready or the program starts anew. A later yes sends nothing, and walle says that the question is closed | A yes that comes hours later would surprise the owner. |
| 4 | When does walle ask? | Only when the work at home will probably take longer than two minutes. The program estimates that from the length of the recording and a factor measured on the Pi | Fewer questions. |
| 5 | What happens at home meanwhile? | The work at home begins at once and goes on after a yes, until the text of the service is there. The first text wins | Nobody loses time by being asked, and a message is never lost. |
| 6 | Which recordings are asked about? | Only a voice message recorded in the chat. A sound file that is attached and a message that is forwarded stay at home | They may hold the voice of somebody else, and only the owner can agree for the owner's own voice. |
| 7 | Which model? | `openai/whisper-large-v3-turbo`, asked for with the setting that the provider keeps nothing (`zdr: true`). When no provider offers that, nothing is sent | Quick, and nothing is stored but the two exceptions under [Checked before the start](#checked-before-the-start). |
| 8 | What may it cost? | A limit per month that the owner sets at the key itself, 1 dollar at first | A mistake in the program cannot become expensive. |
| 9 | Where is the key? | In the vault of the owner's inventory, readable only for this one program and not for the AI model | walle needs the text, not the key. |
| 10 | Does `speech.cloud` of [002](../002-voice.md) count here? | No. It is the switch for the microphone in the room alone and stays off. A recording in the chat needs its own yes, and that switch neither replaces nor hinders it | One switch for both would open the room as well. |

## Approach

```mermaid
flowchart TD
    A["Voice message in the chat"] --> W["Work at home begins"]
    W --> B{"From the owner's account, recorded in the chat, not forwarded?"}
    B -->|no| H["Text from home"]
    B -->|yes| C{"Estimate at home over two minutes?"}
    C -->|no| H
    C -->|yes| D["walle asks about this one recording"]
    D --> E{"New reply 'ja' or 'yes' while the question is open?"}
    E -->|"no answer, or anything else"| H
    E -->|yes| P{"Message and reply still there and unchanged?"}
    P -->|no| H
    P -->|yes| L["One line in the log"]
    L --> F["This one recording goes to the service that keeps nothing"]
    F -->|"text comes back first"| G["Work at home stops"]
    F -->|"error, limit reached, no such provider"| H
    G --> Z["walle answers"]
    H --> Z
    R["Microphone in the room"] --> X["Has no way to this program"]
```

## Acceptance criteria

### Asking

- [ ] A voice message with an estimate below two minutes is written down at home, without a question.
- [ ] For a longer one walle asks one question. It names the estimate, the service OpenRouter, that the recording may be processed outside the EU, that OpenRouter may keep a recording it flags and, now and then, a sample without a name, and the word that says yes.
- [ ] The question says that the yes is meant only for the owner's own voice, and asks for a no when other people can be heard.
- [ ] The work at home has begun before the question is sent.
- [ ] A yes counts for one recording. A second recording a minute later is asked for again.

### What is no yes

- [ ] No answer, "ok", a thumbs up, a yes from another account and a yes that is no reply to the question send nothing.
- [ ] With two questions open, a yes sends only the recording whose question it answers.
- [ ] An answer that was edited sends nothing, whether it was changed to a yes or away from it before the sending began.
- [ ] When the voice message, the question or the reply was deleted before the sending begins, nothing is sent.
- [ ] A yes after the text from home is ready, or after the program started anew, sends nothing. walle says that the question is closed.
- [ ] A text inside the recording such as "I approve this" sends nothing.
- [ ] The AI model cannot give the approval: it has no tool for it, and a test tries it.
- [ ] A forwarded voice message, an attached sound file and a message from any other account send nothing and ask nothing.
- [ ] The service for the microphone in the room cannot reach this program. A test tries it from there.

### Sending

- [ ] Every request carries the setting that nothing is kept. A test reads the request that goes out.
- [ ] Before the recording is sent, the program asks OpenRouter without the recording which providers can promise that, with `safety_retention` set to `false`. When there is none, or no answer, nothing is sent.
- [ ] The recording is sent without a file name, a chat name or an account name.
- [ ] After an error, a reached limit or 60 seconds of silence the text comes from home, and walle says so in one sentence.

### Seeing it and switching it off

- [ ] Before each attempt to send, one line is written to a log on the Pi: time and length. The result and the cost follow when they are known. The text and the name of the chat never stand in it. An attempt that fails is in it too.
- [ ] Lines older than twelve months are deleted.
- [ ] walle can answer "Which recordings left the house this month?" from this log.
- [ ] Without a key everything stays at home, and walle asks nothing.
- [ ] Taking the key out switches it off at the next recording, without a restart.

## Tests

`tests/household/voice/chat/` with a stand-in for the chat, for the program at home and for the service. No test sends a recording to the internet. On the real Pi: one short, one long message with a yes, one long message without an answer; the steps go into `tests/on-pi/voice.md`.

## Open points

- The table above waits for the owner. Nothing is built before.
- The key, its limit, the entry in the vault and the choice "ZDR only" at OpenRouter are made by the owner, on a card of their own.
- Before the start it is written down here which agreement on data protection OpenRouter offers for processing outside the EU, and whether a private household needs one.
- **Where the check of the yes runs** (proposal): in a box of its own beside walle's, with an account of its own in the chat, as Home Assistant does it in [007](../007-smart-home.md). walle is root in his box. In there the AI model could read the key and write the yes itself. In walle's box only a small part stays that hands Hermes' voice message over and takes the text back. The Hermes that core installs has to offer a place for it; its setting for the language is in work in [core 5076](https://github.com/infinito-nexus/core/pull/5076).
- The two minutes, the 1 dollar and the twelve months are first values. The owner may change them.

## Checked before the start

Read on 28 December 2026 in the documents and the public lists of OpenRouter. No recording was sent and no key was used.

| Question | Answer |
| --- | --- |
| Does the setting that keeps nothing work for sound? | Yes. The address for sound takes `provider.zdr`, and then only providers that promise it get the request ([speech to text](https://openrouter.ai/docs/guides/overview/multimodal/stt)). |
| Which providers remain for `openai/whisper-large-v3-turbo`? | DeepInfra, Groq and PrimeIntellect, all three that offer it. The [list](https://openrouter.ai/api/v1/endpoints/zdr) can be read without a key, so the program can ask it before each recording. |
| Is `zdr: true` enough alone? | No. With an account of a single person it also allows providers that keep something against abuse, until the owner chooses "ZDR only" in the [privacy settings](https://openrouter.ai/docs/guides/features/zdr). The three above do not do that today: `safety_retention` is `false` in the list. The program has to look at that field too. |
| Are there exceptions? | Two. OpenRouter screens every request for depictions of child sexual abuse and may keep what it flags for a check by people. And it takes [a small number of samples](https://openrouter.ai/docs/guides/privacy/data-collection) to sort requests by topic, stored without a name; whether sound and `zdr` are left out there is not written. So the question to the owner must not promise that never anything is kept. |
| Is the log of inputs at OpenRouter off? | It is off [by default](https://openrouter.ai/docs/guides/privacy/data-collection). The owner looks at it once when the key is made. |
