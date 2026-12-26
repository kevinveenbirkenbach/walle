import re

from tests.setup.guides._markdown import VALUE

NAME = r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+"
PLACEHOLDER_NAME = re.compile(rf"<({NAME})>")
ASSIGNED_NAME = re.compile(rf"^(?:export\s+)?({NAME})={VALUE}\s*(?:#.*)?$")
NAME_SPAN = re.compile(rf"`({NAME}|[A-Z][A-Z0-9]+(?==))(?:=[^`]*)?`")
SENTENCE = re.compile(
    r"(?:(?![.;!?]\s|\||\n\s*\n|\n\s*(?:[-*+]|\d+\.)\s).)+", re.DOTALL
)
SETTINGS_FILE = re.compile(r"config\.env(?:\.example)?|[\w<>*/.]*\.ya?ml|host_vars")
ANY_SETTING = r"`[A-Z][A-Z0-9_]*`"
ENUMERATION = re.compile(rf"{ANY_SETTING}(?:(?:,|,? and|,? or)\s+{ANY_SETTING}){{2,}}")
EXPLAINED = re.compile(r"`([A-Z][A-Z0-9_]*)(?:=[^`]*)?`")
ITEM = re.compile(r"\s*(?:\||(?:[-*+]|\d+[.)])\s)\s*(?P<names>(?:`[^`]*`[\s,/]*)*)")


def is_about_config_env(text):
    """Args:
        text: a piece of a guide.

    Returns:
        True when config.env is the only settings file it names.
    """
    files = SETTINGS_FILE.findall(text)
    return bool(files) and all(file.startswith("config.env") for file in files)


def lists_settings(line, listed):
    """Args:
        line: a line of a guide.
        listed: True when the line above belongs to a list of settings.

    Returns:
        True for a heading or a line with a colon at its end that is about
        config.env, and for the rows and list items below it.
    """
    if ITEM.match(line) or not line.strip():
        return listed
    introduces = line.startswith("#") or line.rstrip().endswith(":")
    return introduces and is_about_config_env(line)


def names_listed_for_config_env(prose):
    """Args:
        prose: a Guide's text without its code blocks.

    Returns:
        (line, name) for every `NAME` at the start of a row or an item in a
        list of settings, or of a table row that names config.env.
    """
    found, listed = [], False
    for number, line in enumerate(prose.split("\n"), 1):
        listed, item = lists_settings(line, listed), ITEM.match(line)
        if item and (listed or ("|" in line and is_about_config_env(line))):
            name_span = EXPLAINED if listed else NAME_SPAN
            found += [(number, name) for name in name_span.findall(item["names"])]
    return found


def names_next_to_config_env(prose):
    """Args:
        prose: a Guide's text without its code blocks.

    Returns:
        (line, name) for every `NAME` whose nearest settings file in the same
        sentence or table cell is config.env.
    """
    found = []
    for sentence in SENTENCE.finditer(prose):
        files = list(SETTINGS_FILE.finditer(sentence[0]))
        for name in NAME_SPAN.finditer(sentence[0]) if files else ():
            distances = {
                max(file.start() - name.end(), name.start() - file.end()): file[0]
                for file in files
            }
            if distances[min(distances)].startswith("config.env"):
                start = sentence.start() + name.start()
                found.append((prose.count("\n", 0, start) + 1, name[1]))
    return found


def unknown_settings(repository, guide):
    """Args:
        repository: the Repository.
        guide: a Guide.

    Returns:
        (line, message) for every name written as a setting of config.env that
        config.env.example does not hold: <NAME>, `NAME` next to config.env or
        in a list of its settings, and NAME=value without a command behind it,
        unless the code here writes that name itself.
    """
    pieces = guide.spans + guide.blocks
    named = names_next_to_config_env(guide.prose)
    named += names_listed_for_config_env(guide.prose)
    for line, text in pieces:
        named += [(line, name) for name in PLACEHOLDER_NAME.findall(text)]
        named += [
            (line, name)
            for name in ASSIGNED_NAME.findall(text)
            if not re.search(rf"\b{name}\b", repository.code)
        ]
    return [
        (line, f"config.env.example has no setting {name}")
        for line, name in sorted(set(named))
        if name not in repository.settings
    ]


def unexplained_settings(repository, guides):
    """Args:
        repository: the Repository.
        guides: every Guide of the repository.

    Returns:
        (path, line, message) for every setting of config.env.example that
        README.md and the guides below docs/ do not name in a code span of its
        own. A mere list of three or more settings explains none of them.
    """
    explained = {
        name
        for guide in guides
        if guide.path == "README.md" or guide.path.startswith("docs/")
        for name in EXPLAINED.findall(ENUMERATION.sub("", guide.prose))
    }
    return [
        (path, line, f"no guide explains the setting {name}")
        for name, (path, line) in repository.settings.items()
        if name not in explained
    ]
