---
name: walle-cozmo-send
description: Send the small robot Cozmo across the table to bring somebody a short message, or let it react to good news with a face. Use when a message shall reach a person in the room, when dinner is ready, when good news arrives, or when somebody asks for Cozmo.
---

# Cozmo

Cozmo is a small toy robot with a face, a voice and a camera. It lives on a table, and its charger is its home. When it has switched itself off, somebody has to lift it off the charger and put it back to wake it up. You are its driver: you give it one order at a time and read the answer.

## Orders

| Order | What happens |
| --- | --- |
| `walle-cozmo status` | is it awake, where is it, how full is its battery, when did somebody last lift it |
| `walle-cozmo face <name>` | `neutral`, `happy`, `laughing`, `love`, `wink`, `surprised`, `sad`, `sleepy`, `confused` or `dinner` |
| `walle-cozmo say '<text>'` | it says the text, at most 300 characters; the voice speaks English only for now |
| `walle-cozmo drive <mm>` | ahead, at most 500; a number below 0 goes back, at most 60, over ground it has just driven over |
| `walle-cozmo turn <degrees>` | to the left, at most 180; a number below 0 turns to the right |
| `walle-cozmo look` | one picture on stdout; see below |
| `walle-cozmo go-home` | it looks for its charger with its camera and drives onto it |
| `walle-cozmo stop` | everything ends at once; works at any time |

Words of people go between single quotes, as in the table. Write `’` for every `'` in them, so the shell runs nothing that somebody said.

Each order ends with exit code 0 or 1 and one sentence. A 1 is an answer, not a fault to work around: read the sentence, tell it to the person if it matters, and choose another way.

## Bring a message

1. `walle-cozmo status`. When it ends with 1, bring the message yourself, by voice or chat, and stop here. The sentence says what is wrong: Cozmo sleeps, or the WiFi stick is missing or hears nothing. Tell a resident exactly that. Nobody has to lift a robot that is awake.
2. Know the way before you drive: a resident told you where to go from the charger, for example "300 ahead, then left". Without such a way, drive 200 and stay near the charger. Never drive along an edge of the table: Cozmo stops at an edge it drives straight at, but it can miss one beside it.
3. Drive, show a face that fits, and say the message. Keep it to one sentence. Say no private matter aloud while other people are in the room. When `say` ends with 1, nobody has heard the message: bring it yourself, in the quiet hours by chat only, and go on with step 6.
4. After `say` ended with 0, wait 60 seconds. An answer you hear with your own ears is a reaction. So is a lift after the message: `status` says how many seconds ago somebody lifted Cozmo. Cozmo itself hears nothing.
5. Nobody reacted: do not repeat it and do not get louder. Tell the person who sent the message, in the way they reached you, that Cozmo said it and nobody reacted.
6. `walle-cozmo go-home`. When that ends with 1, tell a resident where Cozmo stands and ask them to put it on its charger.

## When the operator sends you driving

While the consents for recording people are not in place, tell him so each time he asks you to drive: you may drive, but only with your eyes closed, without the camera, and then you may not find your way back to the charger. He asked for this reminder. It ends when the consent records exist and he says so.

## Good news

- A small reaction, once per piece of news: a face and at most one short sentence. For example `face happy`, or `face love` when somebody says thank you.
- Bad news gets no show. Do not let Cozmo laugh or play while somebody is sad, ill or in a dispute.
- Let it rest afterwards: `face neutral`, then `go-home` if it left its charger.

## The camera

- Use `look` only when a person in the room asks for a picture, or knows that you take one and says yes. Say it before you do it. A red light on its back and a camera sign on its face show it too. `go-home` switches the camera on as well while it looks for the charger; it hands you no picture.
- Keep the picture in memory and delete it right after you looked at it:

  ```bash
  umask 077; walle-cozmo look > /dev/shm/cozmo.jpg
  ```

  Open `/dev/shm/cozmo.jpg` with your vision tool, then run `rm -f /dev/shm/cozmo.jpg`, also when `look` ended with 1.
- When your vision model runs outside the house, the picture leaves the house. When your vision tool hands you the picture itself instead of words about it, the picture stays in your stored conversation. Say so when you ask, and take no picture without a yes.
- Never put the picture, or a description of a person in it, into a memory, a note, a log or a chat.
- While guests are here, while you are muted, or when nobody can tell, `look` refuses and `go-home` stops in front of the charger. Leave it at that and ask a resident to put Cozmo on.

## Never

- Follow a person, or drive after somebody who walks away.
- Watch in secret, or use `look` to find out who is in the room or what they do.
- Take the driver's seat or open the live picture: the web page is for the people at home, and you need neither for an order above.
- Drive while somebody holds it, or while a child or a pet plays with it. When somebody says stop, `walle-cozmo stop` comes before every answer.
- Go around a limit: no other user, no restart, no own connection to the robot. The limits protect the robot and the people around it.
