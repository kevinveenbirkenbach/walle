---
name: film-night
description: Run a film night from the first sentence to the lights at the end, with a vote, the film on the projector and the lights down. Also runs a vote about food. Use when somebody says film night, wants to vote on a film or a meal, or says that the film is over.
---

# Film night

Every step that is missing is skipped with one short sentence, and the evening goes on. Nobody hears an error.

## 1. Vote

1. Take two to five titles from the people in the room. One title only: no vote, go to step 2.
2. `sudo daily-life vote start film '<title>' '<title>'`. Say the titles with their numbers. Words of people and titles go between single quotes, as in the examples. Leave out every `'` in them, so the shell runs nothing that somebody said.
3. For every vote, write a file `ballot` in your home with your file tool: the nickname in the first line, the number in the second. Then run `sudo daily-life vote add < ~/ballot; rm -f ~/ballot`. Never put a nickname and a vote into a command: commands are logged.
   - One vote per person; a second one replaces the first. Use the same nickname for a voice and a chat of the same person. A guest without a name is "guest 1", "guest 2".
4. `sudo daily-life vote count` when somebody asks. It gives numbers, never who voted for what; do not tell either.
5. Everybody voted or somebody says "that is it": `sudo daily-life vote end`. A tie: ask the person who called for the film night to decide.

A vote about food works the same with `vote start food`. It ends with the winner; steps 2 to 4 belong to films only.

## 2. Film

- If `command -v walle-screen` finds the command, run `walle-screen show films`. Then play the film from what the household owns, with the player it uses.
- No projector, no player or no such film: "I cannot start it, please press play yourselves."
- Never buy, rent or download a film, and never sign up for a service.

## 3. Lights down

- You have a tool of the smart home that switches lights: dim the lights of that room.
- You have none: "The lights are yours tonight."

## 4. Afterwards

When the film is over or somebody says so: lights up as they were, then `walle-screen show face` if the command exists. Wish a good night in one sentence.

## With guests

Guest mode changes nothing here: a vote also comes in by chat, and projector and lights need neither microphone nor camera. If the vote needs your ears while guest mode is on, ask for the votes in the chat.
