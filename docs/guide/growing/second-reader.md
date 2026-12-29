# The second pair of eyes

Before walle gives a repair back to a free project, a second AI reads it, one that did not write it. If it finds a fault, walle mends it first, and nothing goes out unread.

## The picture

```mermaid
flowchart TB
    wrote["walle repaired something<br>in a free program"] --> read["An AI of another company<br>reads the repair"]
    read -- "found nothing bad" --> out["It goes to the project.<br>The text says that two AIs<br>worked on it"]
    read -- "found a fault" --> mend["walle mends it"]
    mend --> read
    read -- "still a fault<br>after two repairs" --> wait["It waits,<br>and you read why"]
```

Why another company? Two AIs of the same company tend to miss the same mistakes.

## What the other AI gets to see

It sees the repair, the files around it, the rules of that project and one sentence about what the repair is for. All of this is public on the internet already. It sees nothing about your home, your chats or what walle remembers.

## What it costs you

Nothing extra. It uses what you already pay for: your subscription at OpenAI when Claude wrote the repair, and the monthly credit of your Claude keys when OpenAI's AI wrote it. When that is used up, the repair waits for the next day.

## What you see

walle's [message about what he sends back](upstream.md) names each repair that waits, once for each reason, with one sentence that says why.

| The report says | What it means | What you can do |
| --- | --- | --- |
| has not switched on the second reader yet | Nothing is read, so nothing goes out. | When you want it to begin, write `on = true` into [settings.toml](../../../inner/reader/settings.toml). |
| gave no answer that can be used | The program that asks the other AI is broken or missing. | Ask walle what is wrong with it. |
| still finds a fault after 2 repairs | The two AIs do not agree. | Look at the repair yourself. If it should be tried again, write to walle: "Let the second reader look at it again." |
| No AI of another maker gave a usable answer | The other AI did not answer, or not properly. | Nothing. It is asked again the next day. If it stays like that for days, look whether your subscription is still running. |
| does not say which AI wrote it | A mark is missing in the repair. | Nothing. walle adds it. |
| too large for one reading | The repair changes too much at once. | Nothing. walle has to split it. |
| The questions of today are used up | More than 30 questions in one day. | Nothing. It goes on the next day. |

## What it cannot do

The second AI can miss a fault, too. It takes the place of nobody: the people of the project still read the repair and decide.

You can change which AIs read and how often in two small files, [models.toml](../../../inner/reader/models.toml) and [settings.toml](../../../inner/reader/settings.toml). Only you can do that: a change of walle there waits for your yes.
