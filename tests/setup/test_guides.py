import unittest
from functools import cache
from pathlib import Path

from tests.setup.guides import (
    _commands as commands,
)
from tests.setup.guides import (
    _paths as paths,
)
from tests.setup.guides import (
    _settings as settings,
)
from tests.setup.guides._markdown import read_guide
from tests.setup.guides._repository import Repository

REPOSITORY = Repository(Path(__file__).resolve().parents[2])
PLANS = "docs/requirements/"
INVENTED = "docs/guide/invented.md"
CORRECT = """# Words & signs: `make_it` ⚙️

Run `make deploy`, `REPROVISION=true make provision`, `make diagnose-*` or
`make ask MESSAGE=<file> CONVERSATION=<name>`. The files are `access.yml`,
`docs/guide/setup.md`, `docs/guide/*.md`, `logs/deploy-<host>.log`,
`inventory/live/host_vars/<PI_HOST>.yml`, `logs/deploy-walle.log` and
`scripts/<name>.sh`; `openai/gpt-5.4-mini`, `state.db`, `/etc/hosts.yml` and
[`docs/other.md`](https://example.org/docs/other.md) belong to others,
`guide/setup.md` is short for a file of this repository, and
`sudo apt install make git` or `make: *** No rule` is no command for make.

Set `PI_ADDRESS` in `config.env` and `HERMES_MODEL` in `inventory/vars.yml`.

See [the guide](setup.md#6-say-hello), [the top](#words--signs-make_it-️),
[again](#twice-1), [up](#top), [the look](/docs/look/) and
[the web](https://example.org/#x).

## Twice
## Twice

```bash
cp inventory/vars.example.yml inventory/vars.yml
incus list walle:
make render provision # make sure the Pi is on
make deploy 2>&1 | tee deploy.log
REPROVISION=true \\
  make provision
OTHER_FOLDER=/opt/other make -C ~/other install
```
"""


@cache
def guide(path):
    """Args:
        path: a Markdown file of this repository.

    Returns:
        Its Guide.
    """
    return read_guide(path, REPOSITORY.read(path))


CHECKS = {
    "command": commands.wrong_commands,
    "path": paths.missing_paths,
    "link": lambda repository, page: paths.dead_links(
        repository, page, lambda path: guide(path).anchors
    ),
    "setting": settings.unknown_settings,
}


def wrong_in(page):
    """Args:
        page: a Guide.

    Returns:
        (check, "<path>:<line>: <message>") for everything the four checks find.
    """
    return [
        (name, f"{page.path}:{line}: {message}")
        for name, check in CHECKS.items()
        for line, message in check(REPOSITORY, page)
    ]


class GuidesTest(unittest.TestCase):
    longMessage = False

    @classmethod
    def setUpClass(cls):
        cls.guides = [guide(p) for p in sorted(REPOSITORY.files) if p.endswith(".md")]
        cls.wrong = [
            problem
            for page in cls.guides
            for problem in wrong_in(page)
            if problem[0] == "link" or not page.path.startswith(PLANS)
        ]

    def assert_all_exist(self, check):
        wrong = [message for name, message in self.wrong if name == check]
        self.assertFalse(wrong, "\n" + "\n".join(wrong))

    def test_every_make_command_exists(self):
        self.assert_all_exist("command")

    def test_every_path_exists(self):
        self.assert_all_exist("path")

    def test_every_link_leads_somewhere(self):
        self.assert_all_exist("link")

    def test_every_setting_exists(self):
        self.assert_all_exist("setting")

    def test_every_setting_is_explained(self):
        wrong = [
            f"{path}:{line}: {message}"
            for path, line, message in settings.unexplained_settings(
                REPOSITORY, self.guides
            )
        ]
        self.assertFalse(wrong, "\n" + "\n".join(wrong))


class CounterProofTest(unittest.TestCase):
    def assert_found(self, text, *expected):
        found = [
            f"{name} {message.removeprefix(INVENTED + ':')}"
            for name, message in wrong_in(read_guide(INVENTED, text))
        ]
        self.assertEqual(found, list(expected))

    def test_correct_file_passes(self):
        self.assert_found(CORRECT)

    def test_wrong_target_is_found(self):
        self.assert_found(
            "Run `make deploy`,\nthen `make deploy-everything`.",
            "command 2: the Makefile has no target deploy-everything",
        )

    def test_wrong_target_with_a_capital_letter_is_found(self):
        self.assert_found(
            "Run `make Deploy` or `make deploy Tunnel`.",
            "command 1: the Makefile has no target Deploy",
            "command 1: the Makefile has no target Tunnel",
        )

    def test_wrong_target_in_a_code_block_is_found(self):
        self.assert_found(
            "```bash\ncd walle\nmake render provison\n```",
            "command 3: the Makefile has no target provison",
        )

    def test_wrong_target_in_a_continued_line_is_found(self):
        self.assert_found(
            "```bash\nsudo make \\\n  deplyo\n```",
            "command 2: the Makefile has no target deplyo",
        )

    def test_pattern_without_a_target_is_found(self):
        self.assert_found(
            "`make repair-*`", "command 1: the Makefile has no target repair-*"
        )

    def test_variable_the_target_does_not_read_is_found(self):
        self.assert_found(
            "`make pool-grow SPACE=200GiB`\n\n`MIN_FREE_GB=1 make status`",
            "command 1: make pool-grow does not read SPACE",
            "command 3: make status does not read MIN_FREE_GB",
        )

    def test_variable_the_makefile_overrides_is_found(self):
        self.assert_found(
            "`CONVERSATION=tea make ask MESSAGE=<file>`",
            "command 1: make ask reads CONVERSATION only behind the target",
        )

    def test_variable_the_makefile_passes_on_is_fine_before_the_command(self):
        self.assert_found("`SIZE=200GiB make pool-grow`")

    def test_a_dot_in_a_target_stands_for_itself(self):
        self.assert_found(
            "`make deploy.instance`",
            "command 1: the Makefile has no target deploy.instance",
        )

    def test_a_line_never_runs_on_into_the_next_block(self):
        self.assert_found(
            "```text\nprefix\\\n```\n\n```bash\nmake deplyo\n```",
            "command 6: the Makefile has no target deplyo",
        )

    def test_lines_that_a_file_does_not_have_are_found(self):
        last = len(REPOSITORY.read("Makefile").splitlines())
        bad = ("L0", f"L{last + 1}", f"L{last + 1}-L1", "L5-L3")
        self.assert_found(
            "\n".join(f"[a](/Makefile#{lines})" for lines in ("L1", f"L1-L{last}", *bad)),
            *(
                f"link {line}: Makefile has no heading with the anchor #{lines}"
                for line, lines in enumerate(bad, 3)
            ),
        )

    def test_missing_path_is_found(self):
        self.assert_found(
            "Read `docs/guide/setup.md` and\n`docs/guide/set-up.md`.",
            "path 2: docs/guide/set-up.md does not exist",
        )

    def test_pattern_without_a_file_is_found(self):
        self.assert_found("`scripts/pi/*.md`", "path 1: scripts/pi/*.md does not exist")

    def test_example_path_without_a_file_is_found(self):
        self.assert_found(
            "`scripts/remote/<name>.sh`", "path 1: scripts/remote/*.sh does not exist"
        )

    def test_path_below_a_renamed_folder_is_found(self):
        self.assert_found(
            "`script/render.sh`", "path 1: script/render.sh does not exist"
        )

    def test_ignored_path_no_script_writes_is_found(self):
        self.assert_found(
            "`inventory/live/hosts_vars/<PI_HOST>.yml`, `inventory/live/access.yml`",
            "path 1: inventory/live/hosts_vars/*.yml does not exist",
            "path 1: inventory/live/access.yml does not exist",
        )

    def test_command_with_a_file_from_another_folder_is_found(self):
        self.assert_found(
            "```bash\ncp vars.example.yml vars.yml\n```",
            "path 2: vars.example.yml does not exist",
        )

    def test_dead_anchor_is_found(self):
        self.assert_found(
            "[a](setup.md#5-install-everything)\n[b](setup.md#5-install-all)",
            "link 2: docs/guide/setup.md has no heading with the anchor #5-install-all",
        )

    def test_dead_link_is_found(self):
        self.assert_found(
            '[a]: set-up.md\n<img src="../look/face.png">',
            "link 1: the link set-up.md leads to docs/guide/set-up.md, which does not exist",
            "link 2: the link ../look/face.png leads to docs/look/face.png, "
            "which does not exist",
        )

    def test_anchor_of_a_joined_emoji_keeps_the_joiner(self):
        self.assertEqual(
            read_guide(INVENTED, "## \U0001f469\u200d\U0001f4bb For you").anchors,
            {"\u200d-for-you"},
        )

    def test_unknown_setting_is_found(self):
        self.assert_found(
            "Your `PI_HOST` and `PI_COLOUR` stand in `config.env`.\n\n"
            "`HERMES_COLOUR` stands in `inventory/vars.yml`.\n\n"
            "`ssh <PI_LOGIN>@walle`, `WAIT_LONGER=true`",
            "setting 1: config.env.example has no setting PI_COLOUR",
            "setting 5: config.env.example has no setting PI_LOGIN",
            "setting 5: config.env.example has no setting WAIT_LONGER",
        )

    def test_unknown_setting_in_a_list_of_settings_is_found(self):
        self.assert_found(
            "| `PI_COLOUR` | in `config.env` |\n\nMore of `config.env`:\n\n"
            "| Setting | What |\n| --- | --- |\n| `PI_HOST`, `COLOUR` | a name |\n\n"
            "Set `REPROVISON=true` in `config.env`.\n\n- `CONTENT` is no setting.",
            "setting 1: config.env.example has no setting PI_COLOUR",
            "setting 7: config.env.example has no setting COLOUR",
            "setting 9: config.env.example has no setting REPROVISON",
        )

    def test_a_list_explains_no_setting(self):
        names = [name for name in REPOSITORY.settings if name != "LOG_DIR"]
        text = "Known: `PI_HOST`, `LOG_DIR` and `PI_APPS`.\n"
        text += "\n".join(f"`{name}` is a thing.\n" for name in names)
        for told, expected in (("", ["LOG_DIR"]), ("`LOG_DIR` holds logs.", [])):
            page = read_guide(INVENTED, text + told)
            with self.subTest(told=told):
                self.assertEqual(
                    [
                        message.split()[-1]
                        for _, _, message in settings.unexplained_settings(
                            REPOSITORY, [page]
                        )
                    ],
                    expected,
                )


if __name__ == "__main__":
    unittest.main()
