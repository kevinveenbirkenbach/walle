# Daily life with walle

What you can say to walle in the kitchen, and how to set it up once.

## What you can say

| You say | walle does |
| --- | --- |
| "What is on today?" | tells the day in at most 90 words: what comes next, umbrella, bins, birthdays |
| "Two milk" | writes it on the shared shopping list and says "Two milk noted" |
| "No, not that" | takes the last change back |
| "What do we need?" | reads the list in the order of the shop |
| "Film night!" | asks for a vote, starts the film, turns the lights down |
| "Guests are coming" | stops hearing, seeing, recognising and remembering |

Aloud walle uses the shared calendars only. What stands in your own calendar goes straight to your own chat, as a small file; walle's model never reads it. An entry you mark as private in a shared calendar is left out.

Anybody may switch guest mode on, by voice or in the chat. Only a resident ends it: walle sends a code to your own chat, you write it back, and he hears and sees again.

## Set it up

You need a Nextcloud with the apps Calendar, Tasks and Contacts, and an own account for walle there.

1. Share the shopping list with walle's account and allow it to edit. Share the calendars for the household, the birthdays and the bins without edit rights.
2. Sign in as walle and make an app password under Settings, Security.
3. In the box of walle, run the installer. Run it again after every update of the skills; it keeps your settings.

   ```sh
   sudo bash /var/lib/docker/volumes/hermes_hermes_data/_data/skills/charter/home/daily-life/install.sh /
   ```

4. Fill in the three files it names. Every line there says what belongs into it.

| File | What it holds |
| --- | --- |
| `/etc/walle/daily-life.env` | address of the Nextcloud, name of walle's account, app password |
| `/etc/walle/daily-life.toml` | time zone, list, calendars, coarse place for the weather, chat of the household, one section per person |
| `/etc/walle/walle-guest.toml` | device files, services to stop, memory folders, chat of the household, one line per resident |

Two settings decide who reads what:

- `titles_for_model`: does every model that can answer for walle run in the box? Then `"yes"`, and he says the titles aloud. If one of them runs somewhere else, also one that only steps in, set `"no"`: he tells the times aloud and writes the titles into the chat of the household.
- The own chat of a person is a room with nobody in it but that person and walle. In Matrix its id starts with `!`, not with `@`.

A list or a calendar is named by the last part of its address. A shared one ends with the owner: the list `shopping` of the account `flat` is `shopping_shared_by_flat`. Birthdays that Nextcloud makes from walle's own contacts are called `contact_birthdays`.

Does your Nextcloud use a certificate of your own? Copy it to `/usr/local/share/ca-certificates/<name>.crt` in the box and run `sudo update-ca-certificates`. The check of the certificate cannot be switched off.

The morning round comes on its own only when you ask for it: write "tell us the day every morning at half past seven" in the chat. "Stop the morning round" ends it.

## Guest mode for other services

Two rules hold for everything that runs in the box:

- `/run/walle/mute` exists: no microphone, no camera, no recognition, no new memory. The file holds the name of the service that made it, and only that service removes it.
- `/run/walle/state.json` says `guest` or the mute file exists: do not write another state.

A service that uses microphone or camera or recognises people and does not follow the first rule belongs into `units`. `walle-guest on` stops it and keeps it down. If the mute button is still pressed when guest mode ends, it starts when the button is released. Leave the voice of walle out: it follows the rule by itself.

While guest mode is on, the device files of microphone and camera have no rights, also those of a camera somebody plugs in later. The service `walle-guest` sees to that, also over a restart.

From your computer, `make guest-status` shows whether a process still holds microphone or camera.

## When something is wrong

| You see | Do this |
| --- | --- |
| "The setting ... is missing" or "still holds its placeholder" | fill in that line of the file it names |
| "... waits here and is sent later" | nothing; the cloud was away and the entry is sent with the next command |
| "The cloud refuses the login of walle" | make a new app password and write it into `daily-life.env`; after wrong tries Nextcloud blocks him for up to half an hour |
| "The cloud does not take ..." | the entry waits and is tried again with every command; say "undo" and then the same in other words |
| "Look at the list: nobody can tell whether this arrived" | the answer of the cloud got lost and a phone changed or deleted the entry meanwhile; correct the list if it is wrong |
| "... `/proc/<number>/root/dev/...` can still be opened" | a container has its own copy of that camera or microphone; guest mode closes it within a second. If the sentence stays, run `sudo walle-guest status` as root and look at that process |
| "Guest mode is on, but not tight" | stop what it names; a service goes into `units`, a memory folder must be a real folder and no link |
| "nobody watches for a new device" | `sudo systemctl status walle-guest` says why; run the installer again |
| "The chat of walle ..." | `sudo docker exec -i --user hermes hermes hermes send --to '<chat>'` with a word on its input shows what is wrong |

What was decided and why: [Requirement 008](../requirements/008-daily-life.md).
