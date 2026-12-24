import re

MOST_GROUPS = 8
CLOCK = r"[012]\d[0-5]\d"
JOINT = r"(?!\D{0,4}[ /]-\d)(?:(?!\. )[ ./()\u2010-\u2015\u2212-]){1,5}"
HARMLESS = re.compile(
    r"(?<!\d)\d{4}-\d\d-\d\d(?:[ T_-][0-2]\d[-.:][0-5]\d(?:[-.:][0-5]\d)?)?(?![-.:]?\d)"
    r"|(?<![\d./-])[0-3]\d([./-])[01]\d\1(?:\d{4}|\d\d)"
    r"(?:,? [0-2]\d[.:][0-5]\d)?(?![./-]?\d)"
    r"|(?<![\d.])[+-]?\d{1,3}(?:\.\d{3}){1,2}(?!\.?\d)"
    r"|(?<![\d.])0\.\d+(?!\.?\d)"
    rf"|(?<!\d){CLOCK}{JOINT}{CLOCK}(?!\d)(?!{JOINT}\d)"
)
LONE_ZERO = re.compile(r"\(0\) ?|(?<!\d)(?<!\d[.,])0 (?=[1-9])")
PAIRS = re.compile(
    r"(?<!\d)0[1-9]\)?([ ./\u2010-\u2015\u2212-])\d\d(?:\1\d\d){3}(?!\1?\d)"
)
NUMBER = re.compile(rf"(?<![^\W_])\(?\+?\d+(?:{JOINT}\d+)*(?![^\W_])")


def is_phone(groups):
    """Args:
        groups: groups of digits that follow each other.

    Returns:
        True when they begin with a phone number without a plus.
    """
    digits = "".join(groups)
    sizes = [len(group) for group in groups]
    if re.match(r"00[1-9]", digits):
        return sizes[0] > 1 and len(digits) >= 10
    if re.match(r"0[1-9]\d", groups[0]):
        return len(digits) >= (8 if len(groups) > 1 else 9)
    return digits[0] != "0" and is_foreign(digits[0], sizes)


def is_foreign(first, sizes):
    """Args:
        first: the first digit.
        sizes: number of digits in each group.

    Returns:
        True for a number written as 555 123 4567 or as 49 170 1234567.
    """
    if len(sizes) < 3:
        return False
    american = sizes[:3] == [3, 3, 4] and first != "1"
    return american or (sizes[0] < 4 and 1 < sizes[1] < 6 and sizes[2] > 5)


def has_phone(line):
    """Args:
        line: one line of text.

    Returns:
        True when the line holds a phone number in a usual form.
    """
    line = LONE_ZERO.sub("0", HARMLESS.sub(",", line))
    if PAIRS.search(line):
        return True
    for number in NUMBER.findall(line):
        groups = re.findall(r"\d+", number)
        if number.lstrip("(").startswith("+"):
            size = sum(len(group) for group in groups[:MOST_GROUPS])
            if size >= (8 if len(groups) > 1 else 9):
                return True
        starts = range(len(groups))
        if any(is_phone(groups[start : start + MOST_GROUPS]) for start in starts):
            return True
    return False
