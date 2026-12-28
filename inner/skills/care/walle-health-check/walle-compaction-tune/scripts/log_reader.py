import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

NAME = re.compile(r"agent\.log(\.\d+)?")
STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}")
CALL = re.compile(r" \[([^\]]+)\] agent\.conversation_loop: API call #\d+: .*? in=(\d+) .*?latency=([\d.]+)s")
MARK = "context compression attempt telemetry: "
SLACK = 1


@dataclass(frozen=True)
class Call:
    """Args:
        at: when the answer was there, in seconds.
        session: the chat it belongs to.
        began: when the question was sent.
        tokens: size of the prompt.
    """

    at: float
    session: str
    began: float
    tokens: int


@dataclass(frozen=True)
class Compaction:
    """Args:
        at: when it was done, in seconds.
        session: the chat it belongs to.
        limit: the limit that held for the model of this chat.
        trigger: why Hermes started it.
    """

    at: float
    session: str
    limit: int
    trigger: str


def compaction(at, text):
    """Args:
        at: time of the line.
        text: the JSON record at its end.

    Returns:
        The compaction, or None when the attempt changed nothing.

    Raises:
        ValueError: the record does not look as expected.
    """
    record = json.loads(text)
    try:
        if record["commit_status"] != "committed":
            return None
        found = Compaction(at, record["session_id"], record["effective_threshold"], record["trigger_source"])
    except (KeyError, TypeError) as error:
        raise ValueError("unknown record") from error
    if not isinstance(found.limit, int) or not isinstance(found.session, str):
        raise ValueError("unknown record")
    return found


def event(line):
    stamp = STAMP.match(line)
    if not stamp:
        return None
    if MARK in line:
        return compaction(datetime.fromisoformat(stamp[0]).timestamp(), line.partition(MARK)[2])
    call = CALL.search(line)
    if not call:
        return None
    at = datetime.fromisoformat(stamp[0]).timestamp()
    return Call(at, call[1], at - float(call[3]), int(call[2]))


def parts(folder):
    """Args:
        folder: the folder of the logs.

    Returns:
        The parts of the log, newest first: when the log rotates meanwhile, a part is read twice and none is missed.

    Raises:
        FileNotFoundError: there is no log.
    """
    found = sorted(path for path in folder.iterdir() if NAME.fullmatch(path.name))
    if not found:
        raise FileNotFoundError(f"no agent.log in {folder}")
    return found


def events(folder):
    """Args:
        folder: the folder of the logs.

    Returns:
        Every call and compaction once, and the number of records that could not be read.
    """
    found, unread = set(), set()
    for path in parts(folder):
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                try:
                    found.add(event(line))
                except ValueError:
                    unread.add(line)
    return found - {None}, len(unread)


def floor_of(span, is_over):
    """Args:
        span: prompt sizes between a compaction and the next one.
        is_over: whether the next one has come.

    Returns:
        The smaller one of the first two, because the log sometimes gives a call more tokens than its model can take.
        None while the second one is still to come.
    """
    return min(span[:2]) if len(span) > 1 or (is_over and span) else None


def span_after(done, end, chat):
    """Args:
        done: the compaction.
        end: when the next one was done.
        chat: the events of the chat.

    Returns:
        The prompt sizes between both. A call that was under way during the compaction still had the old prompt.
    """
    calls = [each for each in chat if isinstance(each, Call)]
    return [call.tokens for call in calls if done.at - SLACK <= call.began and call.at < end]


def chat_cases(chat, triggers):
    """Args:
        chat: the events of one chat in their order.
        triggers: causes of a compaction that follow the limit.

    Returns:
        One case for each compaction. Its runway is None when nothing before it can be counted, or when the
        compaction before had no effect.
    """
    done = [each for each in chat if isinstance(each, Compaction)]
    ends = [each.at for each in done[1:]] + [math.inf]
    cases, runway = [], None
    for each, end in zip(done, ends, strict=True):
        span = span_after(each, end, chat)
        floor = floor_of(span, end != math.inf)
        is_by_limit = each.trigger in triggers
        cases.append({"at": each.at, "limit": each.limit, "is_by_limit": is_by_limit, "floor": floor, "runway": runway})
        runway = len(span) if floor is not None and floor < each.limit else None
    return cases


def read(folder, triggers):
    """Args:
        folder: the folder of the logs.
        triggers: causes of a compaction that follow the limit.

    Returns:
        The cases of all chats in their order, only times and numbers, and the number of unread records.
    """
    found, unread = events(folder)
    chats = defaultdict(list)
    for each in sorted(found, key=lambda each: each.at):
        chats[each.session].append(each)
    compacted = {each.session for each in found if isinstance(each, Compaction)}
    cases = [case for session in compacted for case in chat_cases(chats[session], triggers)]
    return sorted(cases, key=lambda case: case["at"]), unread
