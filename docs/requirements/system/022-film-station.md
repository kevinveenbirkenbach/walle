# 022 - The laptop makes walle's films

walle draws films, picture by picture. His small computer needs a whole night and half a day for one episode of his podcast. The laptop of his owner has a graphics card. After this work walle puts an order into the cloud folder, and a little later the film lies there.

## User Story

As the owner I want that my laptop makes walle's films by itself, so that he can work alone and go on talking to us meanwhile.
As the owner I also want that nothing walle sends can read my files or reach the internet from my laptop.

## Decisions of the owner (26 December 2026)

1. The laptop looks for new orders every 5 minutes, with a timer and without a model.
2. It makes every film walle orders as soon as the order is there, without a question, and hands it to him. This replaces the hours from 22 to 8 of the same day.
3. It makes one film at a time.
4. walle does the sound, the cut and the publishing.

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | Where does the page of walle run? | In a container without a network, without rights, with a file system that can only be read | The pages are programs nobody read before. Rejected for now: a virtual machine. It is tighter, but does not get the graphics card without a big change to the laptop. |
| 2 | How does the film come out? | Through the output of the container, with a limit in size | So the container needs no folder it may write to. |
| 3 | What when the laptop is needed in between? | The film is made in pieces of 500 pictures. Before each piece the station looks whether the laptop is free, and later goes on after the last piece | A film of 26,590 pictures may take hours. |
| 4 | What does walle get? | One film without sound, a short report, the sums, and `FERTIG` as the last file. When it failed: `FEHLER.txt` with one sentence | Thousands of single pictures would be 25 GB in the cloud. |
| 5 | What when the laptop has other work? | It waits: less than 30 % of the memory free, less than 20 GB of the disk, a processor above 94 degrees (the middle one of five readings, because it jumps by 20 degrees within a second), or a busy graphics card | The owner's work goes first. |

## Approach

```mermaid
flowchart TD
    A["walle puts an order into the cloud folder,<br>FERTIG as the last file"] --> B["Timer, every 5 minutes"]
    B --> C{"Is the laptop free?"}
    C -->|no| B
    C -->|yes| D{"Copy the order.<br>Are the sums and all values right?"}
    D -->|"values wrong"| E["FEHLER.txt with one sentence"]
    D -->|"files not complete, up to three hours"| B
    D -->|yes| F["Locked container makes 500 pictures"]
    F -->|"page failed, third time"| E
    F -->|"more to do"| C
    F -->|"all there"| G["Put the pieces together, count the pictures"]
    G --> H["Film, report, sums, then FERTIG"]
```

## Acceptance criteria

- [x] An order without `FERTIG` is left alone. An order with an answer is never made again (`test_station.py`).
- [x] A link or a value out of its limits ends the order with one sentence, before anything of it runs (`test_order.py`, `test_station.py`).
- [x] A wrong sum, a missing or an additional file lets the order wait, because the cloud may still be copying. After three hours it ends with one sentence (`test_order.py`, `test_station.py`).
- [x] An order that fails, whatever it holds, never keeps the next one from its film (`test_station.py`).
- [x] An order that was changed under the same name starts from the beginning (`test_station.py`).
- [x] The page finds no network, no file of the laptop besides its own order, and no place to write that stays (`test_lock.py`, in a real container; without the graphics card, for which the toolkit of NVIDIA adds the files of its driver).
- [x] The film has exactly the ordered number of pictures, else it is not handed over (`test_page.py`, `test_station.py`).
- [x] Two drawings of the same picture that differ in one point by more than the limit stop the film, up to the limit they do not (`test_page.py`, with the real ffmpeg).
- [x] A film that was interrupted goes on after its last piece (`test_station.py`).
- [x] A fault of the laptop, such as a missing program, is never written down as a fault of the order (`test_station.py`).
- [x] A page that hangs is ended after 30 minutes (`test_lock.py`).
- [x] `make films-off` ends all of it. `make films-status` shows the next look and the last lines (`test_switch.py`).
- [x] The time a film takes stands in the guide, measured ([Films from the laptop](../../guide/films.md)).

## Tests

`tests/setup/films/` for the order, the pieces and the answers. The first real film is the piece of walle's chess film.

## Open points

- Pictures with a transparent background, for figures that walle repeats in the cut.
