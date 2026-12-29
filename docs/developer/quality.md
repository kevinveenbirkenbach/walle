# Quality

How changes to this repository are checked.


This repository follows [infinito-nexus/quality](https://github.com/infinito-nexus/quality). `make quality` checks the staged changes with an installed `quality` (`nix profile install github:infinito-nexus/quality/<release-tag>`); `.github/workflows/quality.yml` gates every pull request and every push to `main` with Quality's reusable workflow, pinned to a release commit that Dependabot moves.

Neither `tests.yml` nor `quality.yml` starts again when only the title or the text of a pull request changes. A changed target branch starts nothing either: push a commit, or close and reopen the pull request.

## Tests

`.github/workflows/tests.yml` runs every test below `tests/` on each pull request to `main` and each push to `main`: one job per folder directly below `tests/` and one for the test files beside them. A folder that holds only folders gives its place to them, so each of them gets a job. Every folder that holds test files runs in a process of its own, with an empty place for compiled files. The page of the run shows per folder how many tests ran, were skipped, with the reason, and failed. Tests that hang are stopped after ten minutes. The job `result` is red when any folder is red. It also runs when a cancel stopped a job it needs, and is red then, as when such a job was skipped without a reason.

A folder is also red when `unittest` would leave something out without a word: a folder without an `__init__.py`, a name that does not follow `test_something.py`, or a file named like that without a test of its own. It is red, too, when fewer tests ran than were found, or when a test changes a file of the checkout, whatever the name of that file is. Helpers and shared classes therefore get another name.

The tests of the toy robot Cozmo need the libraries of its service, which that job does not install, so it skips them. `.github/workflows/entry-cozmo.yml` runs all of them against a simulated robot and a real browser, whenever a file of Cozmo changes.

When a file of the [smart home](smart-home.md) changes, the job `home` of `tests.yml` runs `make test-home` against a real Home Assistant. It takes about 45 minutes. The image in it is the one core pins: move both together. The job `result` does not wait for it, so look at it yourself before you merge.

When a part of [growing](../../scripts/pi/grow/README.md) changes, the job `journey` of `tests.yml` lets one skill go the whole way between two containers.

The block below does the same at home from the root of the repository, with Python 3.14, Node and git installed. A package that a test needs stands in `tests/requirements.txt` with its exact version and hashes: add the line `name==version`, then run `uv pip compile --universal --python-version 3.14 --only-binary :all: --emit-build-options --generate-hashes --no-annotate --no-header tests/requirements.txt -o tests/requirements.txt`.

```sh
python3.14 -m venv ~/.venvs/walle-tests
. ~/.venvs/walle-tests/bin/activate
python -m pip install --require-hashes --requirement tests/requirements.txt
python -m unittest discover -s tests -t . -v --durations 5 </dev/null```
