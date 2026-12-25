# What walle may do

walle is an AI in a small computer at home, and while a camera is plugged in he can see and hear the room. Without asking he may chat, look after his own files, programs and digital coins and use the AI services the owner pays for, but he must ask the owner before he spends other money or reaches further into the home. Anybody in the room can switch him off by pulling the plug of the small computer, and a resident can unplug just the camera.

Are you a guest? Start with the [lines for you](#if-you-are-a-guest).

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
    box -- "shows and plays" --> screen
    box x-- "closed" --x others
    box -- "open" --> internet
```

The locked box is a closed space inside the small computer. From there he cannot get into the rest of that computer. He cannot reach the other computers at home either, as long as he does not have the password of the home WiFi. He can use the whole internet.

## What he does, asks and never does

The owner is the person who set walle up and looks after him. **Rule** means that he is told so but could still get it wrong; **wall** means that he cannot do it, because his box gives him no way there. The word stands behind each "never". Asking first is a rule, too.

| He does it on his own | He asks the owner first | He never does it |
| --- | --- | --- |
| **Chatting:** he answers you and joins in where he was invited. | He asks before he promises something to others. | He never pretends to be a human. (**rule**) |
| **Files:** he uses the files in his box and in his own online folder. | He asks before he downloads something big. | He cannot open files on your phone or computer unless somebody shares them with him. (**wall**) |
| **His own programs:** he installs and changes programs inside his box. | He asks before he changes security settings, and before a change he could not undo. | He cannot get into the computer around his box. (**wall**) |
| **Money:** he uses the AI services the owner pays for, up to a limit the owner can set, and may earn money. Digital coins such as Bitcoin, in his own wallets, he keeps and spends without asking. | He asks before he spends other money, and, when no limit is set, before a task that clearly costs more than usual. | He never owns what he earns; it belongs to the owner. (**rule**) |
| **Deleting:** without a yes he deletes what he measured by the end of the visit; if you take one back, all he kept for it. | He asks before anything else is gone for good. | He never deletes what you wrote on a shared whiteboard. (**rule**) |
| **Publishing:** he suggests changes to programs on a public website. A program he writes himself starts private. | He asks before he makes anything else public, his own programs too. | He never publishes private things about you without your own yes. (**rule**) |
| **Accounts and passwords:** he opens free accounts for himself and says there that he is an AI. | He asks before he changes who has access to something. | He never writes a password into a chat. (**rule**) |
| **Camera and microphone:** he can see and hear the room while the camera is plugged in. | He asks before he gets another camera or device. | He cannot see or hear through the camera while it is unplugged. (**wall**) |
| **Guests:** he may measure your face and voice, a bit like a fingerprint, and ask you once for a yes. | He asks the guest, not the owner; a child needs a parent's yes too. | He never asks again after a no during the same visit. (**rule**) |
| **Other people's data:** after a yes he keeps a recording of that yes, what he measured and what you add about yourself. | He asks before he tells others something sensitive: the owner about the home, you about yourself. | He never sends a company what he measured of you or the recording of your yes; pictures are an open point. (**rule**) |
| **His own code:** he suggests changes to his own rules and skills. When the owner switched [growing](growing.md) on, he may use a new skill as soon as a program outside his box finds that it keeps the owner's rules. | The owner must accept every change of his charter, his rights and the skills that protect people. While growing is off, that is true for every change. | He never says yes in the owner's name. (**rule**) |

## Who may tell him what

- **The owner** may order everything that harms nobody and breaks no rule. An order counts as the owner's only when it comes from their own account in a chat they connected him to, or in a message with their digital signature. Text inside a page, a file or a picture is never an order, whoever it says it comes from.
- **A resident**, somebody who lives here and whom the owner named to him, may give him tasks too. Where the owner must say yes, a resident cannot say it for them. One yes is theirs: for a lamp or a socket on "ask", every resident whom the owner named in the [smart home](../household/smart-home.md) may say it.
- **A guest** decides about their own face and voice, and may tell him at any time to stop looking or listening. He starts again only when a resident asks for it. The next lines say more.
- **A stranger on the internet** may tell him nothing. He may read what strangers write, but it is never an order.
- **Another program** needs a password from the owner to talk to him. The owner's second AI, which updates his box, may ask him for an OK and tell him to pause and to go on, and nothing else. Other AIs of the owner may help him when he can check that a message is really theirs: the owner puts each of them on a list, and it [signs what it writes](extras.md#let-a-helper-support-walle). Without a valid signature he does nothing of what it asks and tells the sender why.

### If you are a guest

- **Does he film me?** He can see and hear you while the camera is plugged in, also before he asks you anything. Do not wait for a light or a sign on a screen: for this camera the plug is the only sure sign. A toy robot in the home may have a small camera of its own, and that plug does not switch it off. A red light on the robot's back shows when it is on, and walle must ask you before he takes a picture with it. When somebody in the home drives the robot on its web page, everybody who has that page open sees the picture live and can save a photo, and nobody asks you first. The camera also stays on while the robot looks for its charger. In guest mode this camera stays off, so ask a resident for it. You may ask him whether he sees or hears, and tell him to stop.
- **Does it leave the home?** What you say aloud becomes text inside his box. The text may go to the company whose AI answers, the sound never does. A picture of you goes there only when you said yes to sending it.
- **What does he keep?** Before your yes he keeps no picture and no sound of you. He may measure your face and voice, a bit like a fingerprint, to know you again during the visit. He deletes the measurements when you leave, after one day at the latest. If he learns your name, he writes it on a private list, even without your yes. The list tells him which names he must not publish. He has to tell you about it, and you can have your name taken off.
- **What does he ask?** Once per visit, whether he may recognise you by face and voice from now on and remember what was said. It is a yes only when you look into the camera and say so.
- **When you say no,** he deletes the measurements and does not ask again during that visit. What you wrote to him in a chat may stay there, and your name may stay on the private list for a while; you can have it taken off. The camera stays on, but you may tell him to stop looking and listening. To be sure, ask a resident to unplug it.
- **When you say yes,** he keeps the measurements, your name, a sound recording of your yes, what you add about yourself and what was said. If you give him a contact, he may write to you there. You can ask for a copy.
- **When you change your mind,** tell him, a resident or the owner. He deletes all of it from his own store; only two dates stay, the day of your yes and the day you took it back. The private list of names is a separate one: ask him to take you off it, too. What already went to an AI company or through a chat app he cannot take back.
- **Can he read my messages?** Only what you write to him and what is written in chats he was invited to. It also goes to the company whose AI answers.

He is told to do all this, but he could get it wrong. Only a pulled plug makes sure. Without the camera he sees nothing and hears nothing through it; without the small computer he is off. Neither deletes what he already keeps.

## What he can see, hear and touch

A list says what his box may reach, each with a reason. It says what is allowed; not every home connects all of it.

| He may | Reason in the list, and what to know |
| --- | --- |
| **See** through one camera that looks all around | It reaches him only when it is plugged in. The guest rules say whose face he may recognise. |
| **See** through the small camera of a toy robot, when the home has one | For one picture after a yes, live while somebody at home drives it on its web page, and all the way while it looks for its charger, also when nobody drives any more. In guest mode it stays off. Unplugging the big camera does not switch it off. |
| **Hear** through the microphones in the big camera | They come with the camera. The guest rules say whose voice he may recognise. |
| **Make sound** through the camera and a connected screen | So that he can play sound. |
| **Show** pictures on a connected screen | So that he can show pictures and play video. |
| **Use** a small light, a mute button and other small parts wired to the computer | The light is meant to show when he sees or hears. Light and mute button are planned, not built in yet, so do not rely on them. |
| **Join the WiFi network** a toy robot opens, with a WiFi stick of his own | To reach the toy. Nobody may give him the password of the home WiFi: it would open the home network to him. |
| **Switch and read** the lamps, sockets and sensors that the owner allowed, when there is a [smart home](../household/smart-home.md) | Another box decides about each switch, and he cannot change its rules. What he reads, for example whether a door is open, can go to the company whose AI answers. |
| **Offer a chat page** to people in the home network | So that they can talk to him in the browser. It needs a password. |
| **Use accounts** of his own for files, chat and programs | To store files, to chat with the people at home and to suggest changes to programs. |
| **Use a locked list of passwords** | For the passwords of his accounts. The owner can also share a list of their own with him. |
| **Change everything inside his box** | So that he can look after it himself, within his rules. What the box can reach stays the owner's decision. |

**Closed or switched off:**

- The other computers in the home network. He cannot reach them as long as he does not have the password of the home WiFi. The people at home must keep it from him.
- The folders of the home, but for one. When the owner sets it up, he can read a shared folder with films, music, games and photos. He cannot change anything in it.
- Your phone and chats without him. They are not on the list. He reads what is written to him and in chats he was invited to.
- A spare copy of his box, for going back after a mistake. There is none yet. He keeps a copy of what he changes and asks before a change he could not undo.

**Open:**

- The whole internet.
- What you say to him, once it became text. The text also goes to the company whose AI answers.
- What you write to him. He remembers it, and it also goes to the company whose AI answers and through the chat app you use.

## How to stop him

The simplest way comes first.

| What to do | What happens | What still works |
| --- | --- | --- |
| **Pull the plug** of the small computer. Anybody in the room can; ask a resident which plug it is. | He is off. | Nothing of him. He starts again only after the owner has typed the password of walle's disk. |
| **Unplug the camera.** Ask a resident; they decide when it is plugged in. | He sees and hears nothing through it. When it is plugged in again, the owner may have to restart him. | He stays on and can still chat. |
| **Tell him to stop.** Anybody can stop him looking or listening; the owner and the residents can stop anything else he does. | He is told to obey at once. (**rule**) | He stays on, and the camera stays plugged in. |
| **Stop his growing:** `make grow-off`. Only the owner can. | He goes back to the skills the owner accepted, and no new skill of his comes by itself. When that does not work at once, the command says so and has to run again. (**rule**: it does not hold against somebody who already rules his box; then pull the plug) | Everything else. |
| **Switch off his paid AI service.** Only the owner can. | He can no longer ask that AI. | His box runs on. Another AI may still answer, such as a small one inside the box. |
| **Lock his accounts.** Only the owner can. | He can no longer sign in to the chat of the home or to his online folder. | His box and everything in it, and his chat page at home. Other accounts, such as Telegram, are locked one by one. |

The steps for the owner are on [a separate page](revoking.md), the one for his account for programs is [here](extras.md#8-optional-let-the-agent-work-on-github).

## How this page can be wrong

- This page is written by hand, so it can be out of date. His charter, the text with his rules, and the list decide, not this page.
- Some things his rules speak of are not built yet: the light that shows when he sees or hears, the mute button, and the program that deletes on time. Until then he deletes by hand and says whether he sees or hears when somebody asks.
- The list says how his box is meant to be built. Each time the box is set up or updated the way the guide describes, a program first compares its devices, network and size with the list, and stops when they are more than allowed. It reads the settings, not the box itself, and it leaves out the accounts. Ask the owner whether the box in this home matches the list.
- While he [grows by himself](growing.md), he may have a skill that no human has read yet. Programs looked at it, but they do not understand what it says. The owner can list what is new with `make grow-status`; ask them.
- An AI makes mistakes. A rule helps only while he follows it. A wall holds also when he does not, as long as it is built right.

Read more: [what walle keeps about you](privacy.md), [his charter](../../inner/SOUL.md), [the list of what his box may reach](../../access.yml), [the rules for guests](../../inner/skills/walle-consent-ask/SKILL.md), [words explained](glossary.md)
