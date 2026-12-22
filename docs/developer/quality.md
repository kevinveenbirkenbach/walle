# Quality

How changes to this repository are checked.


This repository follows [infinito-nexus/quality](https://github.com/infinito-nexus/quality). `make quality` checks the staged changes with an installed `quality` (`nix profile install github:infinito-nexus/quality/<release-tag>`); `.github/workflows/quality.yml` gates every pull request and every push to `main` with Quality's reusable workflow, pinned to a release commit that Dependabot moves.
