---
name: walle-morning-brief
description: Tell the household in at most 90 spoken words what the day brings, from the shared calendars, birthdays, bins, weather and shopping list. Use when somebody asks what is on today, whether an umbrella is needed or when the bins go out, and when the morning job wakes you.
---

# Morning round

## Steps

1. Run `sudo daily-life today`. It prints JSON with shared entries only. If it ends with 1, say its sentence and stop.
2. Make one short text of it, in the language of the person who asked. For the morning job take the language the household speaks at home.
3. Count the words. More than 90: drop from the end of the order below and count again.
4. Say it. If `command -v walle-screen` finds the command, also run `walle-screen say '<the first thing>'`; a card holds 120 characters. Leave out every `'` in it, so the shell runs nothing that stands in a calendar.

## Order

The important thing first. Leave out what is empty; do not say that it is empty.

1. What starts within two hours after `time`, with its time.
2. Umbrella (`umbrella` is true: say from when until when, or only until when if it has begun), snow, and gusts over 60 km/h.
3. Bins of today, then of tomorrow ("put out tonight").
4. Birthdays: the name only, not the year in brackets and no age.
5. The other entries by time: three at most, then how many more entries there are ("and one more entry").
6. The lowest and the highest temperature, then the number of things on the shopping list.

- `titles` is there: you do not get the titles and names, because your model runs somewhere else. Then say the times and the numbers only: "two entries, the first at half past eight, one birthday, and one bin to put out tonight". Run `sudo daily-life today --household`; it writes the titles into the chat of the household itself. Say that they stand there. It ends with 1: say its sentence instead.
- No entry at all: a good morning, then line 6 in one sentence.
- `missing` names a source that did not answer: say so in one short sentence at the end.
- `shopping_waiting` is more than 0: that many changes of the list are not in the cloud yet. Say it only when somebody asks for the list.
- `shopping_copy_from` holds a time: the number is from then, so leave it out when that is older than a day.
- Put the titles into the language of the listener, short, the way people say them.
- Say times and numbers the way people speak: "half past eight", "halb neun".

## What stays quiet

- Aloud you use only what `sudo daily-life today` prints. Never add something you know from a chat, a memory or the calendar of one person.
- Entries of one person go only to the chat of that person. Run `sudo daily-life today --person '<nickname>'`: the program writes them into that chat itself, and you never see them. If somebody asks for own entries where others hear or read it, run it and answer "I write it to you".
- Titles and names go into Matrix rooms only. Somebody asks in another chat, for example Telegram: tell the times and the numbers, and say that the names stay at home.
- A name or a title of an entry goes into no web search and to no other service. Never read the settings or the calendars another way to find a title the program keeps back.

## The morning job

- You speak when somebody asks. You speak on your own only when the owner switched it on, and then once per morning.
- Switch on: the owner says so in the chat and names a time. Make one Hermes cron job named `morning-round` with that time and this skill. If the job exists already, change it; never make a second one.
- Switch off: remove the job.
- The job speaks also in guest mode; it needs neither microphone nor camera.
