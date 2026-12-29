# What stays, and for how long

What does walle keep about you? This page is for everybody who lives in the house, and for guests. It names what walle keeps about people, why he keeps it, when it goes away and how you have it deleted.

You never need a reason. Tell walle, a resident or the owner: "Forget me", or name the thing that shall go.

## In the house

| What | Why | When it goes away | How to have it deleted |
| --- | --- | --- | --- |
| **What you write to walle** in the chat | so that he remembers what you agreed on | never by itself: old chats are packed, not deleted | tell walle which chat. The chat app keeps its own copy, so delete the message there too |
| **What you ask him aloud**, as text. No sound is kept | the answer needs the text | every night, once it is older than one day, so normally within two days | tell walle, when you do not want to wait. A copy can keep it longer, see below |
| **Your face and your voice as numbers**, your name, and the recording of your yes. No picture | to greet you and to remember what you talked about. He asks you first | without your yes after 24 hours at the latest, with your yes when you take it back | say no, or take your yes back |
| **Your name, street or number on a private list**, when you are one of the people around walle | a guard stops every text with something from this list before it goes online | when you leave the list. After "Forget me" walle asks you whether your name shall come off it too | ask walle whether you are on it, and say that you want to leave it |
| **Your nickname and your points** of a game night | to show the table | with the next game night | say "delete my name" and your nickname |
| **Messages of the smart home that could not be sent yet**, 500 at the most | the chat server can be away for hours, and an alarm must still arrive. With room for few messages, many small ones would push the alarm out | as soon as they are sent. A question goes after 5 minutes. When more than 500 wait, the oldest goes first. After a restart the questions are gone and the rest still waits | nothing to do. A message that was sent stands in the chat, so delete it there |
| **What you type for Cozmo to say** | Cozmo needs the sound of it | at once: Cozmo and its page do not store it | nothing to do, but look at [which voice speaks for Cozmo](#which-voice-speaks-for-cozmo) |
| **What Cozmo sees while somebody drives it** | the driver has to see the table | at once. "Save a photo" puts a photo on the device of the person who pressed it | ask that person |
| **The copies of walle**, encrypted, with everything he kept on that day, also your spoken questions | a broken disk must not end his memory | after about seven months | see below |

## After you were forgotten

walle deletes your folder, your chats with him and every place that surely means you. This stays:

- **Two dates**: when you said yes and when you took it back. No name stands beside them. They keep an old copy of walle from bringing you back.
- **A name or a contact that somebody else here has too.** Your first name may be the first name of a resident, and one phone number may belong to two people. Such a place can mean the one who stays, so walle does not delete it without a look. It still goes when your full name or another sure sign of you stands there.
- **Your name on the private list** of what must not be published, unless you want it off there too.
- **A place that may be about something else**, for example a first name that is an ordinary word. walle asks a resident about each of them.
- **A file nobody can search**, for example a picture. walle names it in his answer.
- **The encrypted copies**, until they run out after about seven months. When an old one is brought back, you are deleted from it before walle starts, and he asks again about each place that may be about something else. When your folder in that copy is broken, nobody finds your name in it any more. The owner is told so and has to ask walle to forget you again.

Do you want to know what stayed? Ask walle in the same talk: "What did you leave, and why?" Later he no longer knows you, so give him your name again and ask him to look for it. When a place is about you, tell him, a resident or the owner which one it is. Then it is deleted too, by hand if need be.

## Outside the house

walle cannot delete what others keep:

- **The AI provider** gets what you write and the text of what you ask aloud. It has rules of its own. Ask the owner which provider it is.
- **The chat server** keeps your messages until you delete them there.
- **What walle published** may have been copied.

## Which voice speaks for Cozmo

The text for Cozmo stays in the box when a voice inside the box speaks it. Only when the owner gave walle's model gateway another voice, the text goes there. The owner can look it up. Open a shell in his box, as [the voice page](../household/voice.md) shows, and type:

```bash
docker exec hermes sh -c 'echo "Authorization: Bearer $OLLAMA_API_KEY"' |
  curl -s -H @- http://127.0.0.1:8081/v1/model/info \
    'http://127.0.0.1:8081/v1/models?include_metadata=true&fallback_type=general' |
  grep -oE '"(model_name|api_base|id)": ?"[^"]*"|"fallbacks": ?\[[^]]*\]'
```

Look for `tts-1`, the voice of Cozmo:

- The `api_base` under its `model_name` is the address the text goes to. `localhost`, an address that starts with `127.` or the name of a container of the box means that the text stays there. Any other address is a service outside, and its name stands in the address.
- The `fallbacks` under its `id` are the models that step in when this voice fails. `[]` means none. Look up the `api_base` of each name there in the same way.
- No line with `tts-1` means that Cozmo has no voice yet, so nothing is sent.

More about walle and you: [Privacy](privacy.md).
