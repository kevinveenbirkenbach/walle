# Films from the laptop

walle lets your laptop make his films. He puts an order into a folder of your cloud, and a little later the film lies there. You do nothing.

## You need

- A Linux laptop with an Intel processor, an NVIDIA graphics card and Docker.
- The [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), which lets Docker use that card.
- A cloud folder that walle may write to and that is copied to the laptop.
- 20 GB of free disk space.

## Switch it on

```bash
make films-on FOLDER=/path/to/your/cloud/walle/podcast/render
```

The first time takes a few minutes. After that the laptop looks for new orders every 5 minutes, by day and by night, and makes one film at a time. It has to stay switched on and awake. When a clean-up of Docker removed the image of the station, the next film builds it again.

| You want | Type |
| --- | --- |
| See what it does | `make films-status` |
| Stop all of it | `make films-off` |

When the laptop is hot or busy with your work, the film waits. A film of three minutes in 1920 x 1080, 4290 pictures, took 19 minutes on a GeForce RTX 3080 Ti, measured on 26 December 2026 while the laptop was busy with other work.

## Is that safe?

An order is a small program that walle wrote, and nobody reads it before it runs. So it runs in a locked box on your laptop. There it has no internet, sees none of your files and can change nothing. Only the film comes out. The box shares the core of the system and the driver of the graphics card with your laptop. A fault in one of these two could open it, so keep your system up to date.

## An order

For walle, and for everybody who wants to order a film:

```text
render/auftraege/2026-12-26_name/
  auftrag.json
  quelle/index.html, and everything the page needs
  SHA256SUMS
  FERTIG
```

- `auftrag.json` names `seite` (the page below `quelle/`), `erstes_bild`, `letztes_bild`, `bilder_pro_sekunde`, `breite` and `hoehe`.
- The page gives `window.frame(n)`: picture `n` as a PNG data URL, counted from 1. `window.ready` is a promise that ends when everything is loaded.
- The same number must always give the same picture, without chance and without a memory of the picture before. Each piece of 500 pictures starts with a fresh page, and the film would jump there. The laptop draws every picture twice and compares the two, point by point. It stops the film when one point differs by more than 30 steps, red, green and blue added up, each from 0 to 255. So it does not find a part that has nearly the colour of what lies behind it, and none that is missing in both drawings.
- `SHA256SUMS` names every file but itself and `FERTIG`. `FERTIG` is empty and comes last.

The answer lies in `render/ergebnisse/` under the same name: `bilder.mp4` without sound, `protokoll.json`, `SHA256SUMS` and `FERTIG`. When it did not work, `FEHLER.txt` says why. An order whose files are not all there gets three hours before that, because the cloud may still be copying. Order it again under a new name.
