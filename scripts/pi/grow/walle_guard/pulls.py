from walle_grow.judge import WALLE, Reason

ILL = "He fell ill when this was new. It is tried again when it changes, or something that came with it."


def pulls_of(state):
    """Args:
        state: a live state.

    Returns:
        Number, commit and title of each pull request in it.
    """
    return [[pull.number, pull.head, pull.title] for pull in state.joined]


def brings(state, live):
    """Args:
        state: a live state.
        live: the pull requests he has.

    Returns:
        Those in it that he does not have yet. Without one the owner merged or closed something, and nobody else has a
        say in that.
    """
    there = [pull[:2] for pull in live]
    return [pull for pull in pulls_of(state) if pull[:2] not in there]


def ill(failed, state):
    """Args:
        failed: what he fell ill with.
        state: the live state everybody can work out.

    Returns:
        The pull requests in it that were new when he fell ill, as long as each of them is what it was.
    """
    there = [pull[:2] for pull in pulls_of(state)]
    found = {}
    for entry in failed:
        fresh = [pull[:2] for pull in entry["fresh"]]
        if all(pull in there for pull in fresh):
            found |= {tuple(pull): [Reason(WALLE, ILL)] for pull in fresh}
    return found


def has_failed(failed, state):
    """Args:
        failed: what he fell ill with.
        state: a live state without what made him ill.

    Returns:
        Whether he fell ill with exactly this, or with the owner's main alone.
    """
    return any(entry["commit"] == state.commit or (not entry["fresh"] and entry["main"] == state.main) for entry in failed)


def with_new(failed, entry):
    """Args:
        failed: what he fell ill with.
        entry: what he fell ill with just now.

    Returns:
        All of it. When a main of the owner alone made him ill, the pull requests that came with it are not to blame.
    """
    alone = not entry["fresh"] and entry["main"]
    return [*(each for each in failed if not alone or each["main"] != entry["main"]), entry]
