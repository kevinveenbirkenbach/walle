# 012: Names stay private

walle writes a note about his day and wants to share it on GitHub. The note names somebody he lives with, and GitHub never forgets. So his push stops before it leaves the box, tells him where to look, and he writes the note again without the name.

## Why

walle works in public repositories and lives in a private home. He writes skills, stories and reports about what happens there, so a name slips in easily. A review finds it too late: the push itself makes it public, and an old commit stays readable after the branch is cleaned.

## Decisions

All of them are proposals until this requirement is merged.

| Question | Decision | Why |
|---|---|---|
| Where is it checked? | In walle's box, before `git push` sends anything. | A check on GitHub sees the name after it is public. |
| Where is the list of names? | In a private file in the box, outside every repository. | A public list of residents would be the leak itself. |
| May walle keep such a list? | Yes, for this one purpose: only what a text could give away, a visitor only as long as needed. Everybody on it knows about it and can have the entry deleted. | It serves the people on it, who do not want to be published (GDPR Art. 6(1)(f)), inside a private household (Art. 2(2)(c), as in the skill walle-consent-ask). No legal advice. |
| What is read? | Every commit that is new for the remote: added lines, file names, message, author, branch and tag name. | A later commit that removes a name still publishes the earlier one. |
| What happens on a hit, or without a list? | The push stops. | A guard that fails open protects nobody. |
| What does the message say? | Commit, file and line of the list, never the word. | walle copies messages into chats and pull requests. |
| How does a new clone get the guard? | Through git's template folder. | A step per clone is forgotten. |
| What about texts outside git? | The same check reads a draft before walle posts it. | Titles and comments never pass through a push. |

## Approach

```mermaid
flowchart LR
    push["git push"] --> hook["pre-push hook<br>in every clone"]
    hook --> guard["private_words.py"]
    list["private list<br>in the box"] --> guard
    guard -- nothing found --> github["GitHub"]
    guard -- word found, no list --> stop["Stop: place and line,<br>never the word"]
    draft["draft of a pull request<br>or comment"] --> guard
```

The skill [walle-name-protect](../../../inner/skills/home/walle-name-protect/SKILL.md) holds the steps for walle.

## Acceptance criteria

- [x] A push with a listed word in an added line, a file name, a message, an author, a branch name or a tag ends with an error, and the remote has no new ref.
- [x] A word that a later commit of the same push removes still stops it.
- [x] A push that takes a word away which is already public goes through.
- [x] What counts as already public is what the place has that the push goes to, not what another place has.
- [x] Capitals, accents, `ue` for `ü`, a genitive s, invisible signs and the escapes of JSON, YAML, HTML and web addresses, also one inside the other, do not hide a word, neither in a text nor in the list; a longer word that only contains it does not stop the push.
- [x] No other JSON escape hides a word either: not a letter written as two escapes in a row, not `\n` or `\t` right before the word, and not `\/` or `\"` inside it.
- [x] The name of a new file is read as a whole, with every sign in it. A commit is read as it is stored, with every header, also when git shows another one in its place. A name or a commit in other letters than UTF-8 counts as a file the guard cannot read.
- [x] A phrase is found when nothing, a line break, spaces, a dash or the sign of a comment stand between its words, also when a commit only adds the second half of it.
- [x] Without the list, or with an empty or damaged one, nothing is sent.
- [x] A push with a file the guard cannot read stops until walle says for its commit that he opened it. A pointer of Git LFS and a file that is no valid UTF-8 count as such a file.
- [x] No message of the guard contains the word it found.
- [x] A clone made after the set-up is guarded without a further step, as long as git takes its hooks from the usual folder.
- [x] When git is told to take them from another folder (`core.hooksPath`), the set-up guards that folder, or says clearly that the clone is not guarded.
- [x] A hook that a clone already has in the usual folder stays, and the set-up names it.
- [x] A push of commits to a named remote through the hook of an earlier set-up sends nothing and asks for the set-up. The set-up replaces that hook when nobody changed it; a hook that was joined by hand stays and is changed by hand.
- [x] A push stops when a rule or a name in the settings of git would make the guard ask another place than the one the push goes to.

## Tests

`tests/skills/protected/test_private_words.py` pushes from real clones into a local bare repository, one case per criterion.

On walle's box, after the merge: set the guard up as the skill describes, put an invented word on the list, commit it in a scratch clone and push. The push must stop, and GitHub must not show the branch.

## Left out

- Reading pictures, documents and other files without text. The guard stops and names them, and the push goes on once walle says that he opened them.
- Names that are not on the list. Finding unknown names needs a language model, which would have to read every push.
