from .errors import DailyError
from .store import locked


def counted(poll):
    """
    Args:
        poll: the running poll.

    Returns:
        Pairs of choice and number of votes, most votes first.
    """
    votes = list(poll["votes"].values())
    return sorted(((choice, votes.count(index)) for index, choice in enumerate(poll["choices"])), key=lambda pair: -pair[1])


def listed(poll):
    return ", ".join(f"{choice} {number}" for choice, number in counted(poll))


def find(choices, wanted):
    if wanted.isdigit() and 1 <= int(wanted) <= len(choices):
        return int(wanted) - 1
    names = [choice.casefold() for choice in choices]
    if wanted.strip().casefold() in names:
        return names.index(wanted.strip().casefold())
    raise DailyError(f"The vote has no such choice; there are {', '.join(choices)}.")


class Vote:
    def __init__(self, state_dir):
        self.state_dir = state_dir

    def open(self):
        return locked(self.state_dir, "vote", None)

    @staticmethod
    def running(poll):
        if poll is None:
            raise DailyError("No vote is running.")
        return poll

    def start(self, topic, choices):
        choices = [choice.strip() for choice in choices]
        if len(choices) < 2 or not all(choices) or len({choice.casefold() for choice in choices}) < len(choices):
            raise DailyError("A vote needs at least two different choices.")
        with self.open() as (poll, save):
            if poll is not None:
                raise DailyError(f"The vote about {poll['topic']} is still running; end it first.")
            save({"topic": topic, "choices": choices, "votes": {}})
        numbered = ", ".join(f"{number} {choice}" for number, choice in enumerate(choices, 1))
        return f"The vote about {topic} is open: {numbered}."

    def add(self, voter, choice):
        voter = voter.strip().casefold()
        if not voter:
            raise DailyError("The vote needs the name of the voter.")
        with self.open() as (poll, save):
            index = find(self.running(poll)["choices"], choice)
            changed = voter in poll["votes"]
            poll["votes"][voter] = index
            save(poll)
        return f"The vote {'moves to' if changed else 'counts for'} {poll['choices'][index]}."

    def count(self):
        with self.open() as (poll, _save):
            return f"So far: {listed(self.running(poll))}."

    def end(self):
        with self.open() as (poll, save):
            result = counted(self.running(poll))
            save(None)
        best = result[0][1]
        winners = [choice for choice, number in result if number == best]
        if not best:
            return "The vote is over and nobody voted."
        if len(winners) > 1:
            return f"The vote is a tie between {' and '.join(winners)} with {best} each."
        return f"The winner is {winners[0]} ({listed(poll)})."
