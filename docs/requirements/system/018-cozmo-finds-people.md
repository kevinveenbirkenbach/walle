# 018 - Cozmo finds people

Somebody writes to walle in the living room: "Send Cozmo to me." The small robot rolls off, looks around, recognizes the face, drives there, stops in front of the person and is happy. It only ever knows the faces of people who said yes to that. Everybody else is nobody to it.

This page builds on [006](../006-cozmo.md) (the robot and its limits) and [016](016-cozmo-drive.md) (the page to drive it).

## User Story

As a resident who agreed to it, I want Cozmo to look for me by my face and to come to me, so that it can bring me a message without somebody driving it.
As a person who never agreed, I want that it neither keeps nor compares my face for longer than one look, so that I can sit in the same room without a worry.

## Decisions of the owner (25 December 2026, decision 320111b5c486359b)

1. Cozmo recognizes a person **by the face** and keeps that face. Not chosen: a pink sheet somebody holds up, and driving to every person it sees.
2. This becomes a **general mode to look for people**, not a game for one person.
3. The owner agreed that their own face is kept. Everybody else decides for themselves.
4. Only the owner may end guest mode, so that the camera may work again. Not chosen: every resident. This is stricter than decision 10 of [008](../008-daily-life.md).

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | What is kept of a face? | Only a row of numbers per person, encrypted. No picture, not even a small one | The numbers are enough to compare. Nobody can look at them. |
| 2 | How does somebody agree? | Two times. First as the skill `walle-consent-ask` asks: the person looks into the camera and says yes in the same moment. Then with a yes in their own chat to being looked for. A child agrees together with a parent | To be recognized and to be looked for are two things. The chat also proves who said yes, and there the person chooses who may send Cozmo. |
| 3 | Who may send Cozmo to somebody? | Each person chooses when they agree: "only I" or "everybody who lives here". With "only I" the program sends a code to the own chat of this person and wants it back before Cozmo rolls, as in decision 10 of [008](../008-daily-life.md) | Whoever can look for a person can also find out where they are. That is for this person to allow. A voice or a name proves nothing. |
| 4 | What happens with the face of somebody who never agreed? | It is compared in memory and dropped with the picture. It is not counted, not written down and not mentioned in an answer | "Somebody unknown is in the kitchen" would already be watching people. |
| 5 | Which models? | [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) finds a face (MIT), [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) compares it (Apache 2.0). Both run on the Pi | Small, free and made for computers without a graphics card. Rejected: the models of InsightFace, because they are for research only. Rejected: any service on the internet. |
| 6 | Where does the program live? | A small service of its own beside the one of Cozmo. It gets one picture and answers "this person, left, middle or right, this large" or "nobody I know" | The robot stays the only one that owns its camera, and another camera of the home can use the same service later, each with its own yes. |
| 7 | What is worse, not to find somebody or to take a wrong person for them? | The wrong person. In doubt it goes on looking | Nobody is hurt by a robot that gives up. |

## Out of scope

- Finding out who is at home, when somebody came or left, or where somebody was.
- Feelings, age or health of a person.
- Following somebody who walks away, and driving to a person in a bathroom or a bedroom.
- Other cameras than the one of Cozmo. The service is ready for them, the switch is not.

## Approach

```mermaid
flowchart TD
    A["Somebody: 'Cozmo, come to me'"] --> B{"Did this person agree?"}
    B -->|no| C["One sentence: how to agree"]
    B -->|"yes, for everybody who lives here"| D
    B -->|"yes, only I"| P{"Code from the own chat<br>of this person?"}
    P -->|"no or wrong"| Q["Not allowed"]
    P -->|right| D{"Guests, muted, quiet hours,<br>low battery, on a table, or nobody said where it stands?"}
    D -->|yes| E["One sentence: why not now"]
    D -->|no| F["Red light on, take one picture"]
    F --> G["Face service: compare in memory"]
    G -->|"the person, far"| H["Turn towards them, drive at most 200 mm"]
    H --> S{"Time over, two rounds, guests, muted,<br>quiet hours, low battery, edge, block or lift?"}
    S -->|no| F
    S -->|yes| L["One sentence why it ends, camera off,<br>back home if it may still drive"]
    G -->|"the person, near"| I["Stop, happy face, message, camera off"]
    G -->|"seen before, now gone:<br>look once more from here"| S
    G -->|"gone in the second look too"| L
    G -->|"nobody it knows"| K["Turn 45 degrees"]
    K --> S
    M["stop, at any time"] --> N["Wheels still, camera off"]
```

## Acceptance criteria

### Saying yes

- [ ] Cozmo only looks for a person who looked into the camera, said yes in the same moment and then answered yes in their own chat. Without the second yes no row of numbers is kept for the search.
- [ ] A child is stored only when a parent says yes in front of the camera too, and answers yes in the parent's own chat.
- [ ] The face service keeps the row of numbers, a nickname, who may send Cozmo, and for each yes the question, the day and the time. No picture is kept anywhere. The recording of the yes stays where the skill `walle-consent-ask` puts it.
- [ ] The file is encrypted and readable for the face service only. No row of numbers stands in a log, a chat, an answer or a backup in clear.
- [ ] A second face in the picture ends the storing with one sentence, so that nobody is stored by accident.
- [ ] Each person can ask what is kept about them and gets it in plain words.

### Forgetting

- [ ] One sentence in the own chat, or the skill `walle-person-forget`, deletes the person at once, and the next search does not know them.
- [ ] A backup that is played back does not bring a deleted person back.
- [ ] A person may also tell a resident that they want to be forgotten. The resident passes it on from their own chat, walle deletes at once and tells the person in the person's own chat. A mistake costs only a new yes.
- [ ] Only the person can change what this person chose. For a child, whatever allows more needs the yes of the child and of a parent, and each of the two alone can take it back. The owner cannot do it for anybody else. The wish to be forgotten is the only one a resident may pass on.

### Looking for a person

- [ ] `walle-cozmo seek <nickname>` starts the search and hands control back at once. For a person who chose "only I" it starts only with the code from the own chat of this person. `status` says that it runs, `stop` ends it.
- [ ] The answer is one of: found, not found, stopped, not allowed, not possible now with the reason. It never says who else was seen, or that anybody was.
- [ ] It turns in steps of at most 45 degrees and drives at most 200 mm between two pictures, on the floor only. Each step is an order of its own and keeps the limits of [006](../006-cozmo.md).
- [ ] It starts only when somebody said, in the chat or on the page to drive Cozmo, that Cozmo stands on the floor. Without that walle asks first. Lifting Cozmo makes the answer worthless.
- [ ] It stops about half a metre in front of the person, by the size of the face in the picture.
- [ ] It ends after ten minutes or two rounds without the person, when guests come or walle is muted, at a low battery, an edge, a block, a lift and in quiet hours. It checks all of this before every single picture.
- [ ] When the person walks away it does not follow. It looks once more from where it stands and then ends.
- [ ] The page to drive Cozmo gets a list "Go to" with the nicknames of those who allowed "everybody who lives here". A click starts the same search with the same rules. The page cannot know who clicks, so nobody who chose "only I" stands in the list.

### People who did not agree

- [ ] A face it does not know leaves nothing behind: no file, no number, no line in a log.
- [ ] In guest mode, while walle is muted, and when nobody can tell, no picture is taken and a running search ends.
- [ ] Only the owner can end guest mode, with the code from their own chat.
- [ ] The red light and the sign on its face are on for every single picture.

### How well it sees

- [ ] With test faces that are drawn or free to use, a wrong person is taken for the right one in at most 1 of 1000 comparisons. The measured numbers stand in the README.
- [ ] The README says up to which distance and in how much light it works with a picture as small as the one of Cozmo, measured with pictures made that small.
- [ ] One picture is judged in less than one second on a Raspberry Pi 5, and the service takes at most 300 MB of memory while it works and gives them back afterwards.

## Tests

| What | Where |
| --- | --- |
| The face service with drawn and free test faces: small, dark, turned, half covered, two at once, a mirror, a photo on a wall | `tests/household/cozmo/faces/` |
| Yes, no, question and forgetting, through the real command line | `tests/household/cozmo/faces/test_consent.py` |
| The search with the simulated robot, each end once | `tests/household/cozmo/seek/` |
| Every rule of the camera kept once and broken once | `tests/household/cozmo/privacy/` |
| The first try with the real robot | `tests/on-pi/cozmo.md` |

No picture of a resident is ever a test picture.

## Open points

- The real robot: how far its camera recognizes a face from the floor, looking up.
- Faces are especially protected data (Article 9 GDPR). Inside one household and with a clear yes this is meant to be a private matter. Before a stranger uses it in a shop, an office or a flat they rent out, a lawyer has to look at it. This page is no legal advice.
