# 002 Voice

Somebody in the flat says "Hey walle, what is for dinner?" and hears the answer aloud, in the language of the question. Everybody in the room sees when walle can hear, because a light and a sign follow the open microphone. One button or one word makes him deaf.

Status: draft. Every decision below is a proposal until the operator accepts it.

## What was tried

Two ways were tried on the same recordings, made with piper voices.

| | A: Hermes' own terminal surface | B: a small listener in front of his API |
| --- | --- | --- |
| Wake phrase "hey walle", English voices | 9 of 79 | 69 of 79 before tuning |
| Wake phrase "hey walle", German voices | 0 of 72 | tuning still runs |
| Runs without a screen | only inside a pseudo terminal; without one `hermes` starts the gateway | yes, a plain systemd unit |
| Question in the same breath as the wake phrase | closes the microphone, beeps and opens it again, so the first words are lost | keeps the microphone open, no word is lost |

Facts behind the table, read in the source of Hermes v1.0.8 and tried in its image:

- The sherpa engine of Hermes uses a small English keyword model and cuts the phrase into English word pieces. The German sound of "Walle" cannot be written with them. The setting `wake_word.sherpa.model_dir` accepts only models with such word pieces.
- The wake listener runs in the CLI, the TUI and the desktop app, not in the gateway. This matches the brief.

## Decisions

1. **Proposal: way B.** The listener hands the text to `/v1/responses` with a named conversation, as `scripts/host/ask.sh` does. So the charter, the skills and the memory of his chats apply. What decided it: way A does not hear German.
2. **Proposal: sherpa-onnx with the phone based keyword model** `sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20` (Apache-2.0 upstream). It spells a phrase in sounds, so German and English "walle" are both on the list. It can only answer with a listed phrase, so no transcript exists before the wake word.
3. **Proposal: the transcript confirms the wake phrase.** After the wake word the local recogniser writes down the whole sentence. If it does not start with the wake phrase, it is dropped and never reaches the agent.
4. **Proposal: German is spoken by the piper voice `de_DE-thorsten-medium`**, data set licence CC0. The core role `svc-ai-speech` has one English voice and ignores the `voice` field, so `tts-1` stays the English voice only.
5. **Proposal: sherpa-onnx 2.x is not used to speak**, because it no longer ships the part that turns text into sounds. `piper-tts` (GPL-3.0-or-later) runs as its own process.

Left out: the German streaming model of Kroko heard German best, but its licence is unclear and some sources call it non-commercial.
