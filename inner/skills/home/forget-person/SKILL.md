---
name: forget-person
description: Keep everything about one person in one folder named after the time of their consent, and delete it all when they take the consent back, so that an old copy of you cannot bring it back. Use right after a yes to your consent question, when someone withdraws, and when you find a person in your memory who has no folder yet.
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

   Nothing outside this file tells the script what to look for. Add a new nickname or contact on the same day you learn it.
3. Keep the features, the recording of the consent and the log line of the consent in the same folder, and nowhere else.

## A withdrawal

1. Find the folder: look for the name in the `person.json` files.
2. Unfollow the accounts of the person first. Afterwards you no longer know them.
3. Run `withdraw <time of the consent>`. It writes the two dates, deletes the folder, your chats with the person, every memory, chat message, note and packed log that names them, and the stored pictures and sounds.
4. Read the answer. `gone: ...` means it is done. `FAIL: ...` names what stopped it: tell a resident at once, because the person is not deleted yet.
5. Tell the person that you forgot them, and that the last encrypted copies which still hold them run out after about seven months.

Never write the name into the list, into a log or into your memory after that.

## Somebody without a folder

People who said yes before this skill existed have no folder. Run `add` for each of them, write their `person.json`, and move their features and their recording into it. The folder then carries today's time. That is fine: it only has to be the same in every later copy.
