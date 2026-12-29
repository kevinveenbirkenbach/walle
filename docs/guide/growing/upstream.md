# What walle sends back

walle improves programs in his own copies of them. When an improvement has run at your home for one day without a fault, a small program suggests it to the place the original comes from. Such a suggestion is called a pull request. This happens once a day, by fixed rules. Before that, [a second AI](second-reader.md) reads each improvement, and without its yes nothing goes out. Only you accept it: press **Merge pull request** for yes, **Close pull request** for no.

## What comes to you

One message in your chat with walle, and only on days when something happened:

| The line says | What you do |
| --- | --- |
| "ist beim Original eingereicht und wartet auf dich" | Open the link, look at it, press yes or no. |
| "wurde nicht übernommen und bleibt liegen" | Nothing. You said no, and it never comes back. |
| "ist übernommen", "ist veröffentlicht" or "sind jetzt im Fork" | Nothing. |
| "wartet auf das Ja des zweiten Lesers" | The line says why. [This table](second-reader.md#what-you-see) says what you can do. |
| "merkt an" | Nothing. The second reader let it go and had a wish. |
| "Aufgabe für walle" | Nothing, he repairs it. One exception: **"enthält jetzt etwas Privates, das öffentlich lesbar ist"**. Then ask him at once what it is. |
| "Der nächste Lauf macht weiter" | Nothing. GitHub had a pause. |

The pull request comes from a branch whose name begins with `upstream-send/`. Only the program changes that branch, so you see nothing it has not checked. When you press no, the change stays away, also under another name.

Before anything is sent, the program searches it for the words on walle's private list, addresses of a home network, numbers of network cards and common keys. A mail address is found only when it is on that list.

There are at most five new pull requests a day, and one at a time for each program. A change that still waits for its day, or that had a fault, is not mentioned.

## The one switch

Write to walle: **"Upstream aus"**. From then on nothing is opened, updated or deleted, neither by the daily run nor by hand. A run that has already begun may still tidy up, but it sends no change any more. What is open stays open. "Upstream an" starts it again.

Without walle: run `make tunnel` on your computer and leave it open. Then, in a second terminal in the folder of this repository:

```bash
. scripts/config.sh
incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" -- docker exec -u hermes hermes touch /opt/data/upstream/stop
```

## Look before it acts

Ask walle: "Was würde Upstream heute tun?" or "Was wartet auf mich?" He looks and changes nothing.
