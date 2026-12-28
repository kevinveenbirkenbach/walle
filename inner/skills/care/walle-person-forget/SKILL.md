---
name: walle-person-forget
description: Keep everything about one person in one folder named after the time of their consent, and delete it all when they take the consent back, so that an old copy of you cannot bring it back. Use right after a yes to your consent question, when someone withdraws, when you find a person in your memory who has no folder yet, and after an old copy of you was brought back.
---

# Forget a person

The Consent section of SOUL.md lets two dates stay after a withdrawal: the date of the consent and the date of the withdrawal. Both stand in one line of `people/withdrawn.csv` in your data folder, without a name. The Pi reads this list every hour. When an old copy of you is brought back, everybody on the list is deleted from it before you start.

Your data folder is `$HERMES_HOME`. Run the script with `python3 ${HERMES_SKILL_DIR}/scripts/forget.py --data "$HERMES_HOME"` and one of the steps below.

## After a yes

1. Run the step `add`. It prints a new folder named after this moment, such as `people/20260814T193207Z`. That name is the time of the consent and the only link to the person.
2. Write `person.json` into the folder, with every name and every contact the person gave:

   ```json
   {"names": ["Full Name", "First name"], "contacts": ["@account:server", "phone number"]}
   ```

   Both lists stay, also when one is empty, and every word stands in quotes. Nothing outside this file tells the script what to look for. Add a new nickname or contact on the same day you learn it.
3. Call the person by the full name, in the spelling of `person.json`, in everything you store. A full name can be deleted at once. A first name can be an ordinary word, such as Will or Mark, or somebody else, so every place with it has to be shown to a resident first.
4. Does a resident or another guest have the same first name? Then write only the full name into `person.json`. Otherwise the script leaves the first name alone everywhere, because it means both.
5. Write only contacts that belong to this person. Never write the contact of a resident into the record of a guest.
6. Keep the features, the recording of the consent and the log line of the consent in the same folder, and nowhere else.

## A withdrawal

1. Find the folder: look for the name in the `person.json` files.
2. Unfollow the accounts of the person first. Afterwards you no longer know them.
3. Look into your Nextcloud and into the database server, as described below. Afterwards you no longer know the names.
4. Run `withdraw <time of the consent>`. It writes the two dates and deletes at once what is certain: the features and the recording, your chats with the person, the stored pictures and sounds, and every memory, chat message, note and packed log with a contact or the full name in it. A phone number that could also be a day, such as 20261223, is no certain contact: the script asks about every place with it, except in programs and settings.
5. Read every line of the answer. There can be several.
   - `gone: ...` means the deletion is done.
   - `ask: ...` means that some places may be about the person, or about somebody or something else. A packed log that holds more than 32 MiB unpacked is among them, because the script reads only its first 32 MiB. Nothing was deleted there. Do the next step.
   - `look yourself: ...` names what the script cannot decide or cannot read: somebody else has the same name or contact, a file is a picture, a sound or a document nobody can search, a text holds more than 32 MiB, or a program or a setting holds a first name or a number that could be a day. Look there, and delete by hand what is about the person.
   - `FAIL: ...` names the files it could not search. The person is not deleted yet. Repair or delete these files and run the step again. Does it still fail? Tell a resident at once.
6. After `ask`: send the file `people/<time of the consent>/ask.txt` to a resident, as a file, and ask which numbers are about the person. Never copy its lines into a chat or a note, because they would be stored once more. Does the list say that a packed log was not looked through to its end? Then tell the resident with the list that its number deletes the whole log, and that a log which stays may still name the person. Never decide yourself. Then run `answer <time of the consent> <places>`. The places are `all`, `none` or numbers such as `1,3-5`. The script deletes them and leaves the others. Does it say `ask` again? Then a place is new or stands elsewhere since the list was made, for example in a packed log. Send the new list and go on in the same way until it says `gone`. No answer yet? Ask again every day, because until then the person is not forgotten.
7. Ask the person whether the name shall come off your private list too (skill `walle-name-protect`), and take out every line about them when they want that.
8. Tell the person that you forgot them, and that the last encrypted copies which still hold them run out after about seven months.

Never write the name into the list, into a log or into your memory after that.

When the full names and contacts of one person stand in more than a twentieth of all chat messages, the script asks about them too. One of them may be an ordinary phrase, or the contact of somebody else.

## Your Nextcloud

The script searches your data folder and nothing else. Do you keep notes, lists, tables or whiteboards in your own Nextcloud account? Search there for the full name, the first name and every contact: file names, the text inside, the calendar and the address book. Then delete what is about the person, also from the trash and from the older versions of a file. In a folder that somebody shares with you, ask them first.

One line of the answer names a file such as `nextcloud/.sync_1a2b3c.db`. That is the list of file names the Nextcloud client keeps. Never change or delete it: the client would bring deleted files back. Let the client sync once after the deletion, then the names of the deleted files leave the list.

## The database server

The database server PostgreSQL belongs to LiteLLM, the gateway to your language models. It keeps there which model answered when and what it cost, but by its settings no question and no answer. So a name stands there only by accident, for example in an error message, or when you installed another program that uses the same server.

Do you have root in your box? Then count the full name and every contact there, one after the other:

```bash
docker exec postgres pg_dumpall -U postgres | grep -c -i -F '<full name or contact>'
```

`0` means that nothing is there. Every other number, or no root in your box: tell a resident, because this script cannot delete it. The logs of the programs in your box can hold a name too. They are overwritten with time.

## After an old copy came back

The Pi deletes everybody on the list from an old copy before you start. It cannot ask a resident, so a folder of such a person stays when something is open. Look for one after every restore: a folder in `people/` whose name also stands in `people/withdrawn.csv`.

- It holds `ask.txt`: go on with step 6 above.
- It holds only `person.json`: a file could not be searched. Go on with step 4 above.

## Somebody without a folder

People who said yes before this skill existed have no folder. Run `add` for each of them, write their `person.json`, and move their features and their recording into it. The folder then carries today's time. That is fine, as long as it happens before the first copy of you is made: a copy that is older than the folder still holds the person, and nothing in it can be matched. So do it at once, for everybody.
