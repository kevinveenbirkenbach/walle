# 027 - One media library for walle and the owner

Pictures, models, voices and films lie in one place, and the owner says piece by piece what walle may see. Today walle knows only the folder somebody copied for him, so the same picture is made, paid for or searched twice.

## User Story

As the owner I want one library with a right at each folder and each piece, so that walle finds and reuses what exists and never sees what is private.
As walle I want to look a piece up before I order a new one, so that no credit is spent on something we have.

## Decisions of the owner, 30 December 2026

| # | Question | Decision |
| --- | --- | --- |
| 1 | One library or two? | One, built into [media-library](https://github.com/kevinveenbirkenbach/media-library). It is the one place for assets (decisions 40801d653d71a727 and f0f3fa2050f9ceef). |
| 2 | Where does a right stand? | At a folder or at a single piece. Without one a piece is private (decision 7d507e03cb637754). |
| 3 | Who builds, who reads? | walle builds, the agents beside the box read each pull request (same decision). |
| 4 | Real shares in the cloud | Only after a yes of their own (same decision). |
| 5 | Where do new pieces go? | Into `assets/media` only (decision d764379afa657b5d). |

## Further decisions, confirmed by the owner on 1 January 2027 (decision 94d29b7eea59a280)

| # | Question | Decision | Why |
| --- | --- | --- | --- |
| 1 | How does a shared piece look? | The list `shared` of a folder names it by its sha256 and the name it has there. The file stays where it is. | No copy, and a changed file is no longer the shared one. |
| 2 | Two rights contradict each other | The stricter one wins, and taking a right back wins over every list | A mistake hides a piece and never shows one. |
| 3 | What never stands in a list for walle? | Voices of people, the figure of the owner, and everything outside the media folder | They are private by their nature. |

## Approach

```mermaid
flowchart LR
    L["Library: field access at folder and piece"] --> C{"Shared?"}
    C -->|"no or unclear"| P["Stays private, walle does not see that it exists"]
    C -->|"yes"| S["List shared: sha256 and name"]
    S --> W["walle searches by words or sha256"]
    W -->|"found"| R["Reuses the piece"]
    W -->|"not found"| O["Asks for the price of a new one"]
```

Order of the work: 1. the field and its check in media-library, 2. the search, 3. the program that compares the lists with the shares in the cloud and shows the difference, 4. the shares themselves after their own yes.

## Acceptance criteria

- [ ] A library without any right validates as before, and every piece in it is private.
- [ ] A piece that is shared is found by walle by words and by sha256, a private one is not, and no message names it.
- [ ] A right taken back removes the piece from every list in the same run. A real share in the cloud ends only with a yes of its own, like every change of a share. Until then the owner sees it at the top as "still open in the cloud", also when the share of a folder above covers the piece.
- [ ] A changed file under a shared name is reported and not handed out.
- [ ] A voice of a person or the figure of the owner in a list for walle fails the check.
- [ ] The program for the shares shows what it would change and changes nothing without a yes.
- [ ] Before walle asks for a price he has searched the library, and the order names what he found.

## Tests

- **Unit**: the rights, the stricter one wins, taking back, changed file.
- **Integration**: a library with private and shared pieces, searched as walle.
- **E2E**: a stand-in for the cloud gets the shares of a list, one right is taken back: the piece leaves the lists at once, its share is named as still open, and after the yes it is gone.
