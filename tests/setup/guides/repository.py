import re
import subprocess
from collections import defaultdict
from functools import cache, cached_property
from pathlib import PurePosixPath
from posixpath import normpath

RULE = re.compile(
    r"^([\w./-]+(?: +[\w./-]+)*) *:(?!=)([^=\n]*)$((?:\n\t.*)*)", re.MULTILINE
)
INCLUDE = re.compile(r"^-?include +(.+)$", re.MULTILINE)
MAKE_ASSIGNMENT = re.compile(
    r"^(?:override +|export +)*(\w+) *(?:::?)?= *(.*)$", re.MULTILINE
)
SETTING = re.compile(r"^(?:export +)?([A-Z][A-Z0-9_]*)=(.*)$", re.MULTILINE)
VARIABLE = re.compile(
    r"\$[({]?(?:value )?([A-Z][A-Z0-9_]*)|environ(?:\.get\(|\[)[\"'](\w+)"
)
FUNCTION = re.compile(r"^(\w+)\(\) \{\n(.*?)^\}$", re.MULTILINE | re.DOTALL)
ASSIGNED = re.compile(
    r"(?:^|[;(])\s*(?:local |export )?([A-Z][A-Z0-9_]*)=", re.MULTILINE
)
COMMENT_LINE = re.compile(r"^\s*#.*$", re.MULTILINE)
OUTPUT = re.compile(r"\$\([^()]*\)")
USE = re.compile(r"\$\{?(\w+)[^}\s\"'/.]*\}?|\{\{ *(\w+)[^}]*\}\}")
ROOT = "WALLE_ROOT"
EXAMPLE = "config.env.example"
CODE = (".sh", ".py", ".yml", ".j2", ".mk", ".example", "Makefile")


def as_pattern(path):
    """Args:
        path: a path that may hold *, ** or ?.

    Returns:
        The regular expression that matches the paths it stands for.
    """
    pattern = re.escape(re.sub(r"\*{3,}", "*", path)).replace(r"\*\*/", "(?:.*/)?")
    return pattern.replace(r"\*", r"[^/\s]*").replace(r"\?", r"[^/\s]")


class Repository:
    def __init__(self, root):
        self.root = root
        listed = self.git("ls-files", "-z").split("\0")
        self.files = {path for path in listed if path and (root / path).is_file()}
        self.folders = {
            str(folder) for path in self.files for folder in PurePosixPath(path).parents
        }

    def git(self, *arguments):
        """Args:
            arguments: a git command without the program name.

        Returns:
            Its output. An exit code of 1 only means that it found nothing.
        """
        done = subprocess.run(
            ["git", "-c", "core.excludesFile=/dev/null", *arguments],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode > 1:
            raise RuntimeError(done.stderr)
        return done.stdout

    @cache
    def read(self, path):
        """Args:
            path: a tracked file.

        Returns:
            Its text.
        """
        return (self.root / path).read_text(encoding="utf-8")

    def named(self, name):
        """Args:
            name: a file name without folders.

        Returns:
            Every tracked path that ends with it.
        """
        return sorted(p for p in self.files if PurePosixPath(p).name == name)

    @cached_property
    def top_folders(self):
        ignored = re.findall(r"^/?([^\s/*!#]+)/", self.read(".gitignore"), re.MULTILINE)
        return {path.split("/")[0] for path in self.files if "/" in path} | set(ignored)

    @cached_property
    def code(self):
        return "\n".join(
            self.read(path)
            for path in sorted(self.files)
            if path.endswith(CODE) and not path.startswith("tests/")
        )

    @cached_property
    def paths_in_code(self):
        examples = "\n".join(self.read(path) for path in self.named(EXAMPLE))
        values = defaultdict(lambda: "*", {ROOT: "."})
        for name, value in SETTING.findall(examples):
            values[name] = value.strip("\"'")
        text = OUTPUT.sub("*", self.code)
        for _ in list(values):
            text = USE.sub(lambda use: values[use[1] or use[2]], text)
        paths = {normpath(path) for path in re.findall(r"(?<![\w.*/-])[\w.][\w.*/-]*", text)}
        return paths | {str(up) for path in paths for up in PurePosixPath(path).parents}

    def is_pieced_together(self, path):
        """Args:
            path: a path or a pattern, from the root of the repository.

        Returns:
            True when a program could join it: a known folder and quoted names,
            the last of which is no file of another folder.
        """
        *folders, name = path.split("/")
        known = "/".join(folders[:2]) in self.paths_in_code
        return known and not self.named(name) and all(
            re.search(rf"[\"']{as_pattern(piece)}[\"']", self.code)
            for piece in [*folders[2:], name]
        )

    @cache
    def holds(self, path):
        """Args:
            path: a path or a pattern, from the root of the repository.

        Returns:
            True when git tracks a file or folder like it, or when git ignores
            it and the code names one like it, whole or in quoted pieces.
        """
        pattern = re.compile(as_pattern(path))
        if any(pattern.fullmatch(known) for known in self.files | self.folders):
            return True
        if not self.git("check-ignore", "--no-index", "--", path, path + "/"):
            return False
        return any(
            pattern.fullmatch(named) or re.fullmatch(as_pattern(named), path)
            for named in self.paths_in_code
        ) or self.is_pieced_together(path)

    @cached_property
    def makefile(self):
        text = self.read("Makefile")
        for line in INCLUDE.findall(text):
            for word in re.findall(r"[\w./*-]*[./*][\w./*-]*", line):
                included = re.compile(as_pattern(word))
                for path in sorted(filter(included.fullmatch, self.files)):
                    text += "\n" + self.read(path)
        return text

    @cached_property
    def targets(self):
        targets = defaultdict(str)
        for names, needs, recipe in RULE.findall(self.makefile):
            for name in names.split():
                if not name.startswith("."):
                    targets[name] += f"{needs}\n{recipe}"
        return targets

    @cached_property
    def fixed_in_makefile(self):
        return {
            name
            for name, value in MAKE_ASSIGNMENT.findall(self.makefile)
            if value != f"$(value {name})"
        }

    @cached_property
    def settings(self):
        found = {}
        for path in self.named(EXAMPLE):
            text = self.read(path)
            for match in SETTING.finditer(text):
                found[match[1]] = (path, text.count("\n", 0, match.start()) + 1)
        return found

    @cached_property
    def derived_from(self):
        texts = [self.read(p) for p in self.named(EXAMPLE) + self.named("config.sh")]
        texts.append(
            "\n".join("=".join(p) for p in MAKE_ASSIGNMENT.findall(self.makefile))
        )
        found = {}
        for name, value in SETTING.findall("\n".join(texts)):
            found.setdefault(name, set()).update(self.variables(value))
        return found

    @staticmethod
    def variables(text):
        """Args:
            text: a piece of a Makefile, a shell script or a Python program.

        Returns:
            The names of the variables it reads.
        """
        return {shell or python for shell, python in VARIABLE.findall(text)}

    def scripts_in(self, text, stems):
        """Args:
            text: a recipe or a script.
            stems: True when a script may be named without its ending.

        Returns:
            The tracked scripts it calls or sources, but config.sh, which names
            every setting and uses none.
        """
        words = {PurePosixPath(word).name for word in re.findall(r"[\w./-]+", text)}
        return {
            path
            for path in self.files
            if path.startswith("scripts/") and path.endswith((".sh", ".py"))
            for name in [PurePosixPath(path)]
            if name.name in words or (stems and name.stem in words)
            if name.name != "config.sh"
        }

    @cache
    def read_by(self, target):
        """Args:
            target: a make target.

        Returns:
            The variables that change what it does: those its recipe reads,
            those its scripts and the functions they call read but do not set,
            and those a setting among them is made of.
        """
        recipe = text = self.targets[target]
        scripts, functions, loaded = self.scripts_in(recipe, stems=True), {}, set()
        while scripts:
            for path in scripts:
                script = COMMENT_LINE.sub("", self.read(path))
                functions.update(FUNCTION.findall(script))
                text += FUNCTION.sub("", script)
            loaded |= scripts
            while called := [name for name in functions if name in text]:
                text += "".join(functions.pop(name) for name in called)
            scripts = self.scripts_in(text, stems=False) - loaded
        names = self.variables(text) - set(ASSIGNED.findall(text))
        names |= self.variables(recipe)
        for needed in set(recipe.split("\n")[0].split()) & set(self.targets):
            names |= self.read_by(needed)
        grown = set()
        while grown != names:
            grown = set(names)
            for name in grown:
                names |= self.derived_from.get(name, set())
        return names
