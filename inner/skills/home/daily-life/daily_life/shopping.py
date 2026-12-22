import uuid
from datetime import datetime
from decimal import Decimal

from . import Away, DailyError, tasks
from .dav import NO_LOGIN, Refused, Throttled, Unreadable
from .store import locked
from .words import Item, parse

HISTORY = 20
TRIES = 5


def empty():
    return {"queue": [], "history": [], "dropped": [], "locked_out": False, "copy": None}


def operation(kind, item, *, undo=False, restore=None):
    return {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "count": str(item.count),
        "unit": item.unit,
        "name": item.name,
        "counted": item.counted,
        "undo": undo,
        "restore": restore,
        "steps": None,
        "beyond": "0",
    }


def item_of(record):
    return Item(Decimal(record["count"]), record["unit"], record["name"], record["counted"])


def taken(task, count):
    whole = count >= task.item.count
    item = task.item.times(min(count, task.item.count))
    return {"count": str(item.count), "unit": item.unit, "name": item.name, "counted": True, "data": task.data if whole else None}


def inverse(op):
    if op["kind"] == "add":
        return [operation("remove", item_of(op).times(Decimal(op["count"])), undo=True)]
    gone = [step["taken"] for step in op["steps"] or () if step.get("taken")]
    return [operation("add", item_of(record), undo=True, restore=record["data"]) for record in gone]


def portions(found, count):
    """
    Args:
        found: tasks that hold the same thing.
        count: how much of it goes.

    Returns:
        One step per task that is needed for it.
    """
    steps = []
    for task in found:
        if count <= 0:
            break
        part = min(count, task.item.count)
        steps.append({"href": task.href, "delta": str(-part)})
        count -= part
    return steps


def after(task, delta):
    return Decimal(0) if delta is None else max(task.item.count + Decimal(delta), Decimal(0))


def left_of(op):
    return sum((Decimal(step["left"]) for step in op["steps"] if "left" in step), Decimal(op["beyond"]))


def merged(items):
    sums = {}
    for item in items:
        sums[item.key] = item if item.key not in sums else sums[item.key].times(sums[item.key].count + item.count)
    return list(sums.values())


def answer(lost, fine, text):
    """
    Args:
        lost: sentence about entries the cloud did not take, or an empty text.
        fine: True when the command did what it should.
        text: sentence about the command.

    Returns:
        The sentence.

    Raises:
        DailyError: something is lost or the command failed.
    """
    if lost or not fine:
        raise DailyError(" ".join(filter(None, (lost, text))))
    return text


class Shopping:
    def __init__(self, config, cloud):
        self.config = config
        self.cloud = cloud

    def open(self):
        return locked(self.config.state_dir, "list", empty())

    def tasks(self):
        found = map(tasks.read, self.cloud.query(self.config.task_list, tasks.KIND))
        return [task for task in found if task and task.open]

    def matching(self, op):
        wanted = item_of(op)
        if op["kind"] == "remove" and not op["counted"]:
            return [task for task in self.tasks() if task.item.name.casefold() == wanted.name.casefold()]
        return [task for task in self.tasks() if task.item.key == wanted.key]

    def plan(self, op):
        found = self.matching(op)
        if op["kind"] == "remove":
            steps = portions(found, Decimal(op["count"])) if op["counted"] else [{"href": task.href, "delta": None} for task in found]
        elif found:
            steps = [{"href": found[0].href, "delta": op["count"]}]
        else:
            steps = [{"href": f"{self.cloud.folder(self.config.task_list)}walle-{op['id']}.ics", "create": True}]
        op["beyond"] = str(sum(task.item.count for task in found[len(steps) :]))
        return steps

    def create(self, op, step, save):
        # Exception: after a lost answer the entry can be there already, even ticked off by now.
        there = self.cloud.get(step["href"]) if step.get("sent") else None
        step.update(sent=True, left=op["count"])
        save()
        if there is None:
            uid = f"walle-{op['id']}"
            data = tasks.rewrite(op["restore"], item_of(op), op["id"], uid) if op["restore"] else tasks.fresh(item_of(op), op["id"], uid)
            self.cloud.create(step["href"], data)
        return True

    def run(self, op, step, save):
        """
        Args:
            op: the operation the step belongs to.
            step: one change of one entry.
            save: writes the file; called before anything is sent.

        Returns:
            False when the entry to add to is gone and a new plan is needed, else True.

        Raises:
            Away: no usable answer came; the same step can run again.
            Refused: the cloud will not do it.
        """
        if step.get("create"):
            return self.create(op, step, save)
        for _ in range(TRIES):
            entry = self.cloud.get(step["href"])
            task = tasks.read(entry) if entry else None
            if task and task.mark == op["id"]:
                step["left"] = str(task.item.count)
                return True
            if task is None or not task.open:
                return op["kind"] == "remove"
            left = after(task, step["delta"])
            step["sent"] = True
            if op["kind"] == "remove":
                step["taken"] = taken(task, task.item.count - left)
            save()
            if self.write(task, left, op):
                step["left"] = str(left)
                return True
        raise Away("The list changes too fast right now.")

    def write(self, task, left, op):
        if not left:
            return self.cloud.delete(task.href, task.etag)
        return self.cloud.replace(task.href, tasks.rewrite(task.data, task.item.times(left), op["id"]), task.etag)

    def apply(self, op, save):
        for _ in range(TRIES):
            if op["steps"] is None:
                op["steps"] = self.plan(op)
                save()
            if all([self.run(op, step, save) for step in op["steps"]]):
                return
            op["steps"] = None
        raise Away("The list changes too fast right now.")

    @staticmethod
    def judge(state, error):
        """
        Args:
            state: content of the file.
            error: the Away or Refused of a request.

        Returns:
            The error to tell.
        """
        if isinstance(error, Refused) and error.status == NO_LOGIN:
            state["locked_out"] = True
        # Exception: after some wrong logins Nextcloud only says "slow down", which would look like a cloud that is away.
        if isinstance(error, Throttled) and state["locked_out"]:
            return Refused(NO_LOGIN, "The cloud refuses the login of walle.")
        return error

    def flush(self, state, save):
        """
        Args:
            state: content of the file.
            save: writes the file.

        Returns:
            None when nothing waits any more, else the error that stopped it.
        """
        while state["queue"]:
            op = state["queue"][0]
            try:
                self.apply(op, lambda: save(state))
            except Unreadable:
                op["dropped"] = True
                state["dropped"].append(str(item_of(op)))
            except (Away, Refused) as error:
                told = self.judge(state, error)
                save(state)
                return told
            else:
                state["locked_out"] = False
                if op["steps"] and not op["undo"] and not op.get("undone"):
                    state["history"] = [*state["history"], op][-HISTORY:]
            state["queue"].pop(0)
            save(state)
        return None

    @staticmethod
    def lost(state, save):
        names, state["dropped"] = state["dropped"], []
        save(state)
        return f"The cloud does not take {', '.join(names)}, so that is dropped." if names else ""

    def request(self, kind, text):
        op = operation(kind, parse(text))
        with self.open() as (state, save):
            state["queue"].append(op)
            save(state)
            trouble = self.flush(state, save)
            lost = self.lost(state, save)
        return answer(lost, *self.report(op, trouble))

    @staticmethod
    def report(op, trouble):
        """
        Args:
            op: the operation somebody asked for.
            trouble: the error that keeps it waiting, or None.

        Returns:
            True when it is done or waits for a cloud that is away, and a sentence.
        """
        item = item_of(op)
        if trouble:
            return isinstance(trouble, Away), f"{trouble} The change of {item} waits here and is sent later."
        if op.get("dropped"):
            return False, ""
        if not op["steps"]:
            return False, f"There is no {item.name} on the list."
        rest = item.times(left_of(op))
        if op["kind"] == "add":
            return True, f"On the list: {rest}."
        gone = [str(entry) for entry in merged(item_of(step["taken"]) for step in op["steps"] if step.get("taken"))]
        named = ", ".join(gone) if gone else item.name
        return True, f"Off the list: {named}; still on it: {rest}." if rest.count else f"Off the list: {named}."

    def add(self, text):
        return self.request("add", text)

    def remove(self, text):
        return self.request("remove", text)

    def undo(self):
        with self.open() as (state, save):
            self.flush(state, save)
            if lost := self.lost(state, save):
                raise DailyError(f"{lost} Nothing else is taken back.")
            op = self.last(state)
            sent = [step for step in op["steps"] or () if step.get("sent")]
            if op in state["queue"] and not sent:
                state["queue"].remove(op)
                save(state)
                return f"Taken back before it was sent: {item_of(op)}."
            op.update(undone=True, steps=sent)
            back = inverse(op)
            state["queue"].extend(back)
            save(state)
            trouble = self.flush(state, save)
            lost = self.lost(state, save)
        item = item_of(op)
        if trouble:
            return answer(lost, isinstance(trouble, Away), f"{trouble} Taking back {item} waits here and is sent later.")
        if not any(change["steps"] for change in back):
            return answer(lost, False, f"There is no {item.name} on the list any more, so nothing is taken back.")
        return answer(lost, True, f"Taken back: {op['kind']} {item}.")

    @staticmethod
    def last(state):
        waiting = [op for op in state["queue"] if not op["undo"] and not op.get("undone")]
        if waiting:
            return waiting[-1]
        if not state["history"]:
            raise DailyError("There is nothing to take back.")
        return state["history"].pop()

    def refresh(self):
        """
        Returns:
            The entries, the time of the copy when the cloud did not answer, the changes that wait, and the trouble or None.

        Raises:
            DailyError: there is neither an answer nor an earlier copy.
        """
        with self.open() as (state, save):
            trouble = self.flush(state, save)
            waiting = [f"{op['kind']} {item_of(op)}" for op in state["queue"]]
            try:
                items = merged(task.item for task in self.tasks())
            except (Away, Refused) as error:
                told = self.judge(state, error)
                save(state)
                if state["copy"] is None:
                    raise DailyError(f"{told} There is no earlier copy of the list.") from error
                return state["copy"]["items"], state["copy"]["at"], waiting, told
            state["copy"] = {"at": datetime.now(self.config.timezone).isoformat(timespec="minutes"), "items": [str(item) for item in items]}
            state["locked_out"] = False
            save(state)
        return state["copy"]["items"], None, waiting, trouble

    def show(self):
        items, at, waiting, trouble = self.refresh()
        with self.open() as (state, save):
            lost = self.lost(state, save)
        listed = f"{len(items)} on the list: {', '.join(items)}" if items else "The list is empty"
        copied = f"The copy from {at} says: {listed}" if at else listed
        waits = f"; waiting: {', '.join(waiting)}." if waiting else "."
        text = f"{trouble} {copied}{waits}" if trouble else f"{copied}{waits}"
        return answer(lost, trouble is None or isinstance(trouble, Away), text)
