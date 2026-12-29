import csv
import re
import subprocess
import unittest

import yaml
from walle_selfcare.memory import table

from scripts.household.backup.pi.walle_backup import trial

from .. import ROOT

SMALLEST_8_GB = 7900
ELSEWHERE = {
    "scripts/household/backup/second/setup.sh",
    "scripts/host/films/units/make.service",
    "scripts/household/selfcare/units/judge.service",
}
SIZES = {"MiB": 1, "GiB": 1024}
SERVICE = re.compile(r"^\[Service\]$", re.MULTILINE)
OWN = re.compile(r"^MemoryMax=(\d+)M$", re.MULTILINE)
STARTED = re.compile(r"--unit[= ](?:([a-z-]+)|\{(\w+)\})")


def service_files():
    """Returns:
        Text of each file of the repository that holds a service, by its path.
    """
    words = ["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard", "scripts", "inner"]
    names = subprocess.run(words, capture_output=True, text=True, check=True).stdout.splitlines()
    files = [name for name in names if name.endswith((".service", ".sh", ".py")) and (ROOT / name).is_file()]
    texts = {name: (ROOT / name).read_text(encoding="utf-8") for name in files}
    return {name: text for name, text in texts.items() if SERVICE.search(text) or STARTED.search(text)}


def boxes():
    """Returns:
        MiB of each box that access.yml knows, by its name in the table.
    """
    access = yaml.safe_load((ROOT / "access.yml").read_text(encoding="utf-8"))
    parts = {table.WALLE: access} | {name: part for name, part in access.items() if "box" in part}
    sizes = {name: part["box"]["limits"]["memory"] for name, part in parts.items() if name != "box"}
    return {name: int(size[:-3]) * SIZES[size[-3:]] for name, size in sizes.items()}


def started(text):
    """Args:
        text: a program that starts a unit without a file.

    Returns:
        The name of each one, also when the program keeps it as a value of its own.
    """
    named = {name if name else re.search(rf'^{value} = "([^"]+)"$', text, re.MULTILINE)[1] for name, value in STARTED.findall(text)}
    return {name.removesuffix(".service") for name in named}


class Table(unittest.TestCase):
    def services(self):
        return [row for row in table.rows() if row.kind == table.SERVICE]

    def test_names_each_service_of_this_repository(self):
        found = service_files()
        installed = {name for name, text in found.items() if SERVICE.search(text)} - ELSEWHERE
        self.assertEqual({row.unit for row in self.services()} - {table.NOTHING}, installed)
        without_file = {name for text in found.values() if "systemd-run" in text for name in started(text)}
        self.assertEqual({row.program for row in self.services() if row.unit == table.NOTHING}, without_file)

    def test_names_each_box_and_gives_none_more_than_it_may_have(self):
        rows = {row.program: row.limit_mib for row in table.rows() if row.kind == table.BOX}
        allowed = boxes()
        self.assertEqual(rows.keys(), allowed.keys() | {trial.NAME})
        for name, most in allowed.items():
            self.assertLessEqual(rows[name], most, name)

    def test_the_important_ones_fit_and_the_others_share_what_is_left(self):
        rest = SMALLEST_8_GB - sum(row.limit_mib for row in table.important())
        self.assertGreater(rest, 0)
        self.assertLessEqual(table.limit(table.GROUP, "walle.slice", "pi"), rest)

    def test_what_runs_before_the_boxes_fits_into_their_room(self):
        starts = sum(row.limit_mib for row in table.rows() if row.importance == "start")
        self.assertLessEqual(starts, table.limit(table.BOX, table.WALLE, "pi"))

    def test_the_programs_of_a_box_fit_into_it(self):
        for place, box in table.INSIDE.items():
            inner = [row for row in table.rows() if row.place == place]
            always = sum(row.limit_mib for row in inner if row.importance == table.ALWAYS)
            group = table.limit(table.GROUP, "walle.slice", place)
            self.assertLess(always + group, table.limit(table.BOX, box, "pi"), box)

    def test_no_program_of_a_group_may_take_more_than_the_group(self):
        for row in self.services():
            if row.importance == "group":
                self.assertLessEqual(row.limit_mib, table.limit(table.GROUP, "walle.slice", row.place), row.program)

    def test_a_service_names_no_other_limit_than_the_table(self):
        limits = {row.unit: row.limit_mib for row in self.services()}
        for name, text in service_files().items():
            own = OWN.search(text)
            if name not in ELSEWHERE and own:
                self.assertEqual(int(own[1]), limits[name], name)

    def test_each_line_is_whole_and_each_name_is_there_once(self):
        with table.FILE.open(encoding="utf-8", newline="") as file:
            lines = list(csv.reader(file, delimiter="\t", quoting=csv.QUOTE_NONE))
        self.assertEqual(tuple(lines[0]), table.Row._fields)
        self.assertTrue(all(len(line) == len(lines[0]) and all(line) for line in lines))
        names = [(row.program, row.place) for row in table.rows()]
        self.assertEqual(len(names), len(set(names)))
        for row in self.services():
            self.assertNotEqual(row.without, table.NOTHING, row.program)
            self.assertIn(row.ends, ("all", "part", "call"), row.program)
            self.assertIn(row.importance, (table.ALWAYS, "group", "start"), row.program)
            self.assertIn(row.guard, (table.YES, table.NOTHING), row.program)
            if row.guard == table.YES:
                self.assertEqual(row.importance, table.ALWAYS, row.program)
