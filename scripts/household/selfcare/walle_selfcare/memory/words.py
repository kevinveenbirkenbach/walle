from walle_selfcare.memory import table

NAMES = {
    table.WALLE: "the box I live in",
    table.HOME: "the box of the smart home",
    table.SECOND: "the box that tests the copy of me",
}
ROOMS = {"pi": "on the Pi", "box": "in the box I live in", "home": "in the box of the smart home"}
GUIDE = "docs/household/selfcare.md"
FITS = "The Pi has {} MiB. The Pi itself, both boxes and every important program may take {} of them, all other programs on the Pi together {}."
ENOUGH = "Together this fits."
SHORT = "That is {} MiB more than the Pi has. Next step: make a limit smaller; " + GUIDE + " says how."
AGAIN = "Next step: run make memory today and tomorrow and compare the numbers."


def name(row):
    """Args:
        row: a line of the table.

    Returns:
        The program as the owner reads it.
    """
    if row.kind == table.BOX:
        return NAMES[row.program]
    if row.kind == table.GROUP:
        return f"the shared memory of all other programs {ROOMS[row.place]}"
    return f"the program {short(row)}"


def short(row):
    """Args:
        row: a line of the table.

    Returns:
        The name for a list and for a command: of a service only the name itself.
    """
    return row.program.rstrip("@-") if row.kind == table.SERVICE else name(row)


def first(row, back):
    """Args:
        row: a program that was stopped for the first time in this hour.
        back: later when it comes with its next turn only, restart when it has no turns.

    Returns:
        What the owner reads.
    """
    begin = f"{big(name(row))} wanted more memory than it may take"
    if row.ends == "call":
        return f"{begin} and was stopped, so what you asked for last is not done. Next step: ask for it once more."
    if back:
        when = "with its next turn" if back == "later" else "when my computer starts again"
        return f"{begin} and was stopped. It comes back {when}; until then, {row.without}."
    return f"{begin} and starts again now; until it is back, {row.without}."


def off(row):
    """Args:
        row: a program that was stopped for the third time in one hour.

    Returns:
        What the owner reads. It ends without a full stop, because the last word is copied.
    """
    return (
        f"{big(name(row))} wanted too much memory three times in one hour and stays off;"
        f" until you start it again, {row.without}. Next step: make start-program PROGRAM={short(row)}"
    )


def guard(row):
    """Args:
        row: a program that protects people or the Pi, stopped for the third time in one hour.

    Returns:
        What the owner reads. Such a program is never kept off.
    """
    return (
        f"{big(name(row))} wanted too much memory three times in one hour. It protects you, so it starts again each time;"
        f" whenever it is away, {row.without}. Next step: run make memory; {GUIDE} says how to give it more."
    )


def full(row):
    """Args:
        row: a box that reached its limit.

    Returns:
        What the owner reads.
    """
    return (
        f"{big(name(row))} was full, so one program in it was stopped, not the whole box; until that is back, {row.without}."
        " Next step: when something is still missing in ten minutes, run make diagnose-containers."
    )


def tight(row, takes, limit):
    """Args:
        row: a program above nine tenths of its limit.
        takes: MiB it takes now.
        limit: MiB it may take.

    Returns:
        What the owner reads.
    """
    if row.kind == table.SERVICE:
        return (
            f"{big(name(row))} takes nearly all the memory it may take, {takes} of {limit} MiB."
            f" If it wants more, only this program is stopped. {AGAIN}"
        )
    return f"{big(name(row))} is nearly full, {takes} of {limit} MiB are taken. If it gets full, one program in it is stopped. {AGAIN}"


def week(rows):
    """Args:
        rows: programs that were above nine tenths of their limit in this week.

    Returns:
        What the owner reads.
    """
    return (
        f"In this week these came close to their memory limit: {', '.join(name(row) for row in rows)}."
        f" Next step: run make memory; {GUIDE} says how to give one of them more."
    )


def differs(uses):
    """Args:
        uses: programs whose limit in the kernel is another one than in the table.

    Returns:
        One sentence and the step that helps.
    """
    inner = [use.row for use in uses if use.row.kind != table.BOX]
    if inner:
        names = ", ".join(name(row) for row in inner)
        return (
            f"The memory limits of my computer work, but not with the numbers of my table for {names}."
            " Next step: run make setup-selfcare."
        )
    parts = [f"{name(use.row)} may take {told(use.limits)} instead of {use.row.limit_mib} MiB" for use in uses]
    wanted = " and ".join(f"{use.row.limit_mib}MiB for {name(use.row)}" for use in uses)
    return (
        f"The memory limits of my computer work, but {' and '.join(parts)}."
        f" Next step: write {wanted} behind memory in inventory/live/host_vars/<PI_HOST>.yml and run make deploy-pi."
        " Do it when nobody needs me, because programs in the box can stop for a moment."
    )


def smaller(use):
    """Args:
        use: a box that may take less than the table says.

    Returns:
        Both numbers and what to do when nobody chose the smaller one. Only a command of the owner says it.
    """
    return (
        f"{big(name(use.row))} may take {told(use.limits)}, and the table says {use.row.limit_mib} MiB."
        f" When you did not choose that, write {use.row.limit_mib}MiB behind memory in"
        " inventory/live/host_vars/<PI_HOST>.yml and run make deploy-pi."
    )


def told(limits):
    """Args:
        limits: MiB as the kernel says them, None for no limit.

    Returns:
        The largest one with its unit.
    """
    return "all memory" if None in limits else f"{max(limits)} MiB"


def big(text):
    """Args:
        text: start of a sentence.

    Returns:
        The same with a capital letter.
    """
    return text[:1].upper() + text[1:]


def line(cells):
    """Args:
        cells: program, takes now, took at most and may take, as text.

    Returns:
        One line of the list.
    """
    first_cell, *numbers = cells
    return f"{first_cell:<74}" + "".join(f"{number:>15}" for number in numbers)


def sums(total, seen):
    """Args:
        total: MiB of memory the Pi has.
        seen: what use.look returned. A limit that runs counts before the one of the table.

    Returns:
        Whether all limits fit into it.
    """
    planned = {row: row.limit_mib for row in table.rows()} | {one.row: total if None in one.limits else max(one.limits) for one in seen}
    important = sum(planned[row] for row in table.important())
    shared = table.limit(table.GROUP, "walle.slice", "pi")
    more = important + shared - total
    return f"{FITS.format(total, important, shared)} {SHORT.format(more) if more > 0 else ENOUGH}"
