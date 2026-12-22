import uuid
from datetime import datetime
from decimal import Decimal

from . import tasks
from .dav import Refused
from .errors import Away, DailyError
from .store import locked
from .words import Item, parse

HISTORY = 20
TRIES = 5
UNREADABLE = (400, 413, 415, 422)


def empty():
    return {"queue": [], "history": [], "copy": None}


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
        "left": None,
    }


def item_of(record):
    return Item(Decimal(record["count"]), record["unit"], record["name"], record.get("counted", True))


def taken(task, count):
    whole = count >= task.item.count
    item = task.item.times(min(count, task.item.count))
    return {"count": str(item.count), "unit": item.unit, "name": item.name, "data": task.data if whole else None}


def inverse(op):
    if op["kind"] == "add":
        return [operation("remove", item_of(op).times(Decimal(op["count"])), undo=True)]
    gone = [step["taken"] for step in op["steps"] or () if step.get("taken")]
    return [operation("add", item_of(record), undo=True, restore=record["data"]) for record in gone]


def merged(items):
    sums = {}
    for item in items:
        sums[item.key] = item if item.key not in sums else sums[item.key].times(sums[item.key].count + item.count)
    return list(sums.values())


class Shopping:
    def __init__(self, config, cloud):
        self.config = config
        self.cloud = cloud

    def open(self):
        return locked(self.config.state_dir, "list", empty())

    def tasks(self):
        return [task for task in map(tasks.read, self.cloud.query(self.config.task_list, tasks.KIND)) if task]

    def plan(self, op):
        found = [task for task in self.tasks() if task.item.key == item_of(op).key]
        if op["kind"] == "add":
            if found:
                return [{"href": found[0].href, "delta": op["count"]}]
            return [{"href": f"{self.cloud.folder(self.config.task_list)}walle-{op['id']}.ics", "create": True}]
        if op["counted"]:
            return [{"href": task.href, "delta": f"-{op['count']}"} for task in found[:1]]
        return [{"href": task.href, "delta": None} for task in found]

    def create(self, op, step, save):
        step["sent"] = True
        save()
        uid = f"walle-{op['id']}"
        data = tasks.rewrite(op["restore"], item_of(op), op["id"], uid) if op["restore"] else tasks.fresh(item_of(op), op["id"], uid)
        self.cloud.create(step["href"], data)
        op["left"] = op["count"]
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
            if task is None:
                return op["kind"] == "remove"
            if task.mark == op["id"]:
                op["left"] = str(task.item.count)
                return True
            left = Decimal(0) if step["delta"] is None else task.item.count + Decimal(step["delta"])
            step["sent"] = True
            if op["kind"] == "remove":
                step["taken"] = taken(task, task.item.count - left)
            save()
            if self.write(task, max(left, Decimal(0)), op):
                op["left"] = str(max(left, Decimal(0)))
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

    def flush(self, state, save):
        """
        Args:
            state: content of the file.
            save: writes the file.

        Returns:
            None when everything is sent, else the error that stopped it.
        """
        refused = None
        while state["queue"]:
            op = state["queue"][0]
            try:
                self.apply(op, lambda: save(state))
            except Refused as error:
                if error.status not in UNREADABLE:
                    return error
                op["refused"] = True
                refused = DailyError(f"The cloud does not take {item_of(op)}, so this change is dropped.")
            except Away as error:
                return error
            else:
                if op["steps"] and not op["undo"] and not op.get("undone"):
                    state["history"] = [*state["history"], op][-HISTORY:]
            state["queue"].pop(0)
            save(state)
        return refused

    def request(self, kind, text):
        item = parse(text)
        op = operation(kind, item)
        with self.open() as (state, save):
            state["queue"].append(op)
            save(state)
            trouble = self.flush(state, save)
            waiting = op in state["queue"]
        return self.report(op, item, trouble, waiting)

    @staticmethod
    def report(op, item, trouble, waiting):
        if waiting and isinstance(trouble, Away):
            return f"{trouble} The change of {item} waits here and is sent later."
        if waiting or op.get("refused"):
            raise DailyError(f"{trouble} The change of {item} waits here." if waiting else str(trouble))
        if not op["steps"]:
            raise DailyError(f"There is no {item.name} on the list.")
        if op["kind"] == "add":
            return f"On the list: {item.times(Decimal(op['left']))}."
        gone = ", ".join(str(item_of(step["taken"])) for step in op["steps"] if step.get("taken"))
        rest = Decimal(op["left"] or 0)
        return f"Off the list: {gone or item.name}." if not rest else f"Off the list: {gone}; still on it: {item.times(rest)}."

    def add(self, text):
        return self.request("add", text)

    def remove(self, text):
        return self.request("remove", text)

    def undo(self):
        with self.open() as (state, save):
            self.flush(state, save)
            op = self.last(state)
            sent = [step for step in op["steps"] or () if step.get("sent")]
            if op in state["queue"] and not sent:
                state["queue"].remove(op)
                save(state)
                return f"Taken back before it was sent: {item_of(op)}."
            op.update(undone=True, steps=sent)
            state["queue"].extend(inverse(op))
            save(state)
            trouble = self.flush(state, save)
        if trouble and not isinstance(trouble, Away):
            raise DailyError(f"{trouble} Taking back {item_of(op)} waits here.")
        return f"{trouble} Taking back {item_of(op)} waits here." if trouble else f"Taken back: {op['kind']} {item_of(op)}."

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
                if state["copy"] is None:
                    raise DailyError(f"{error} There is no earlier copy of the list.") from error
                return state["copy"]["items"], state["copy"]["at"], waiting, error
            state["copy"] = {"at": datetime.now(self.config.timezone).isoformat(timespec="minutes"), "items": [str(item) for item in items]}
            save(state)
        return state["copy"]["items"], None, waiting, trouble

    def show(self):
        items, at, waiting, trouble = self.refresh()
        listed = f"{len(items)} on the list: {', '.join(items)}" if items else "The list is empty"
        parts = [f"{trouble} The copy from {at} says: {listed}" if at else listed]
        parts += [f"waiting: {', '.join(waiting)}"] if waiting else []
        sentence = f"{'; '.join(parts)}."
        if trouble and not isinstance(trouble, Away):
            raise DailyError(sentence)
        return sentence
