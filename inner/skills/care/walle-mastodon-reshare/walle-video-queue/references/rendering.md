# Render without losing work

These rules hold for every film, whoever draws it. The program enforces those about files, memory, places and order; the rest is for the render command you write.

## Before the first picture

1. Finish the sound first. A new voice or cut changes every length.
2. Write the whole list of graphics into `needs`: figures, backgrounds, props, drawings, cover. Do not build the film, a preview or the cover with a stand-in, because a later swap repeats the whole render.
3. Print the last words of each cut range. Speech recognition sets word ends loosely, and a range can drop the last word.
4. Before each paid picture, voice or model ask Robots for availability and price, and wait for the answer. The queue orders nothing that costs credits.

## The render command

- Render pieces of about 60 seconds without sound, keep each finished piece, and join them with the sound at the end. After a break it goes on where it stopped, and a corrected drawing costs only its own pieces. Delete the pieces that hold a changed drawing, or the old picture stays.
- Write to a temporary name and rename it at the end. Exit with an error when anything is missing.
- Repeat a long still picture under a moving overlay in entries of about one second. Otherwise the memory of ffmpeg grows until it is killed.
- Use `ffmpeg -nostdin`, and keep `-t` slightly below the shorter of picture and sound.
- Pause above 78 °C.
- Keep sound, editing and publication on the Pi.

## While it runs

- Look at the job with `show` and at `runs/NAME.log`. Do not start a second render by hand.
- Exit 137 means killed, not always out of memory. A missing `moov` atom can mean that ffmpeg still writes.
- Estimate the end from finished pieces per time, never from a preview.

## For the film station

- The page gives `window.frame(n)` and `window.ready` as the guide `docs/guide/films.md` says. The same number must always give the same picture.
- Everything lies below `source`: libraries, fonts with licence, models. The box has no internet.
- Look at a few pictures of the page yourself before the order. One order may hold a part of a film; never order the same pictures again to fill idle time.
- H.264 has no transparency. Draw the background into the clip.

## After it

The program compares length, streams and checksum and decodes the whole file. It cannot see. Look at samples from the beginning, middle and end when the step `UPLOAD` or `REPLACE` asks for it, and stop there when something is wrong. Say that sound was measured and not heard.
