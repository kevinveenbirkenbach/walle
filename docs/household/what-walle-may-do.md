# What walle may do

walle is an AI in a small computer at home. On his own he may chat, use his own files and look after his own programs, but he must ask the owner before he buys something, deletes something for good or gets more access. Anybody in the room can switch him off by pulling his plug, and the owner can take away all his keys.

## The picture

```mermaid
flowchart TB
    subgraph home["The home"]
        people["People who chat with him"]
        camera["Camera with microphones"]
        box["Locked box: walle lives here"]
        screen["Screen and loudspeaker"]
        others["Files on your phone and computers"]
    end
    internet["Internet and AI services"]
    people <-- "chat" --> box
    camera -- "only while plugged in" --> box
    box -- "picture and sound" --> screen
    box x-- "closed" --x others
    box <-- "open" --> internet
```

The locked box is a closed space inside the small computer. walle cannot reach the rest of that computer.

## What he does, asks and never does

The owner is the person who runs walle. A **rule** is something he is told to follow and could still break; a **wall** is something he cannot pass, because there is no way through. The word in the last column says which of the two holds him back there. Asking first is always a rule.

| He does it on his own | He asks the owner first | He never does it |
| --- | --- | --- |
| **Chatting:** he answers you and joins in where he was invited. | He asks before he promises something to others. | He never pretends to be a human. **Rule** |
| **Files:** he uses the files in his box and in his own online folder. | He asks before he downloads something big. | He cannot open files on your phone or on other computers at home. **Wall** |
| **His own programs:** he installs and changes programs inside his box. | He asks before he changes anything about security. | He cannot change the computer around his box. **Wall** |
| **Money:** he uses the AI services the owner pays for, within the owner's budget. | He asks before every other payment. | He never keeps money he earns; it belongs to the owner. **Rule** |
| **Deleting:** he deletes what he keeps about you when you take back your yes. | He asks before anything else is gone for good. | He never deletes what you wrote on a shared board. **Rule** |
| **Publishing:** he suggests changes to programs on a public website. | He asks before he makes anything from the home public. | He never publishes private things about you without your yes. **Rule** |
| **Accounts and passwords:** he opens free accounts for himself and says there that he is an AI. | He asks before he changes who has access to something. | He never writes a password into a chat. **Rule** |
| **Camera and microphone:** he sees and hears the room while the camera is plugged in. | He asks before he gets another camera or device. | He cannot see or hear while the camera is unplugged. **Wall** |
| **Guests:** he turns a face and a voice into numbers for one visit, then asks once for a yes. | Not the owner but the guest decides about this. | He never asks again after a no during the same visit. **Rule** |
| **Other people's data:** after your yes he keeps your name, the numbers and a recording of that yes. | He asks before he passes on anything sensitive. | He never gives your face or voice data to a company. **Rule** |
| **His own code:** he suggests changes to his own rules and programs. | A human must accept every change to his rules or his access. | He never puts such a change into force himself. **Rule** |

## Who may tell him what

- **The owner** may order everything that harms nobody and breaks no rule. It counts only from the owner's own chat account or in a signed message.
- **A resident** may give him tasks too. What needs the owner's yes still needs the owner's yes.
- **A guest** decides about their own face, voice and data. After a no he deletes the numbers and does not ask again during that visit.
- **A stranger on the internet** may tell him nothing. He may read what strangers write, but it is never an order.
- **Another program** needs a key from the owner to talk to him. The program that updates his box may tell him to pause, and nothing else.

## What he can see, hear and touch

A list says what his box may reach. It says what is allowed; not every home connects all of it.

| He may | Reason in the list |
| --- | --- |
| **See** through one camera that looks all around | It reaches him only when it is plugged in. The guest rules decide whose face he may recognise. |
| **Hear** through the microphones in that camera | They belong to the camera. The guest rules decide whose voice he may recognise. |
| **Make sound** through the camera and a connected screen | So that he can play sound. |
| **Show** pictures on a connected screen | So that he can show pictures and play video. |
| **Touch** the contacts for a small light and a mute button | The light is meant to show when he sees or hears. The list does not say if light and button are built in. |
| **Be reached** on his own chat page | For people in the home network. |
| **Use his own accounts** for files, passwords, chat and programs | To store files, to chat with the people at home and to suggest changes to programs. |
| **Change everything inside his box** | So that he can look after it himself. The edge of the box stays with the owner. |

Before your yes he keeps only numbers of you, no picture and no sound, and deletes them after the visit or after one day at the latest. A no does not switch the camera off. For that, ask a resident to unplug it.

**Closed or switched off:**

- Your phone, your other chats and the other computers at home are not on the list. He reads what is written to him or in a chat he was invited to.
- No folder of the home is shared with his box.
- He cannot save a state of his box and go back to it. That is switched off for now.

**Open:**

- He can reach the whole internet.
- What you write to him also goes to the company whose AI answers.

## How to stop him

The simplest way comes first.

| What to do | What happens | What still works |
| --- | --- | --- |
| **Pull the plug** of his small computer. Anybody can. | He is off. | Nothing of him. He starts again only after the owner has typed the password of his disk. |
| **Unplug the camera.** The residents decide about it. | He sees and hears nothing. | He still chats. |
| **Tell him to stop.** The owner and the residents can. | He has to obey. This is a rule, not a wall. | Everything else. |
| **Take away his AI key.** Only the owner can. | He can no longer ask that AI service. | His box runs on, and a small AI inside it may still answer. |
| **Take away his accounts.** Only the owner can. | He can no longer open his online files and passwords or sign in to the chat of the home. | His chat page at home, his Telegram chat and his account for programs. The owner takes their keys away too. |

[The steps for the owner](../guide/revoking.md) stand on their own page.

## How this page can be wrong

- This page is written by hand, so it can be out of date. His charter and the list decide, not this page.
- The list says how his box is meant to be built. Only the owner can check that the box in this home matches it.
- An AI makes mistakes. A rule helps only as long as he follows it; a wall helps also when he does not.

Read more: [his charter](../../inner/SOUL.md), [the list of what his box may reach](../../access.yml), [the rules for guests](../../inner/skills/guest-consent/SKILL.md), [words explained](../guide/glossary.md)
