import hashlib
import uuid
from datetime import datetime
from decimal import Decimal
from functools import partial

from . import Away, DailyError, tasks
from .dav import NO_LOGIN, Refused, Throttled, Unreadable
from .store import locked
from .words import Item, parse

HISTORY = 20
TRIES = 5
DIGITS = 16


def empty():
    return {"number": 0, "queue": [], "history": [], "unsure": [], "locked_out": False, "copy": None}


def operation(kind, item, *, undo=False, restore=None, steps=None):
    return {
        "id": uuid.uuid4().hex,
        "number": 0,
        "kind": kind,
        "count": str(item.count),
        "unit": item.unit,
        "name": item.name,
        "counted": item.counted,
        "undo": undo,
        "restore": restore,
        "steps": steps,
        "instead": None,
        "beyond": "0",
        "undone": False,
        "refused": False,
        "back": [],
    }


def item_of(record):
    return Item(Decimal(record["count"]), record["unit"], record["name"], record["counted"])


def named(op):
    return f"{op['kind']} {item_of(op)}"


def taken(task, count):
    whole = count >= task.item.count
    item = task.item.times(min(count, task.item.count))
    return {"count": str(item.count), "unit": item.unit, "name": item.name, "counted": True, "data": task.data if whole else None}


def inverse(op):
    """
    Args:
        op: an operation that is done.

    Returns:
        The operations that take back exactly what it did, each on the entry it did it to.
    """
    steps = [step for step in op["steps"] if not step.get("unsure")]
    if op["kind"] == "add":
        item = item_of(op).times(Decimal(op["count"]))
        return [operation("remove", item, undo=True, steps=[{"href": step["href"], "delta": f"-{op['count']}"}]) for step in steps]
    back = []
    for step in steps:
        if gone := step.get("taken"):
            same = None if gone["data"] else [{"href": step["href"], "delta": gone["count"]}]
            back.append(operation("add", item_of(gone), undo=True, restore=gone["data"], steps=same) | {"instead": step["href"]})
    return back


def follow(op, others):
    """
    Args:
        op: an operation that brought an entry back; it now has another address.
        others: the operations that may name the old address.
    """
    for step in [step for other in others for step in other["steps"] or () if step["href"] == op["instead"]]:
        step["href"] = op["steps"][0]["href"]


def effective(op):
    return op["kind"] == "add" or any(step.get("taken") for step in op["steps"])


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
    found = {}
    for item in items:
        found[item.key] = item.times(item.count + found[item.key].count) if item.key in found else item
    return list(found.values())


def fits(op, task):
    """
    Args:
        op: an operation.
        task: a task of the list, or None.

    Returns:
        True when the task is still open and still holds the thing the operation is about.
    """
    if task is None or not task.open:
        return False
    wanted = item_of(op)
    if op["kind"] == "remove" and not op["counted"]:
        return task.item.name.casefold() == wanted.name.casefold()
    return task.item.key == wanted.key


def arrived(op, step, task):
    """
    Args:
        op: the operation.
        step: a step that was sent and got no answer.
        task: the task as it is now, or None when it is gone.

    Returns:
        True when the change is in the task, False when it is not, None when nobody can tell.
    """
    if task is None:
        return True if step["left"] == "0" else None
    if task.mark == op["id"]:
        return True
    seen = step["seen"]
    # Exception: some phones drop the mark when they save, so a changed entry without one proves nothing.
    if step["left"] == "0" or (task.etag and task.etag == seen["etag"]) or (task.mark and task.mark == seen["mark"]):
        return False
    return None


def waits(trouble, what):
    away = isinstance(trouble, Away)
    return away, f"{trouble} {what} waits here{' and is sent later' if away else ''}."


def answer(fine, text):
    if not fine:
        raise DailyError(text)
    return text


class Shopping:
    def __init__(self, config, cloud):
        self.config = config
        self.cloud = cloud
        self.folder = cloud.folder(config.task_list)

    def open(self):
        # Exception: another account or another list must never get what waits for this one.
        place = hashlib.sha256(f"{self.cloud.origin}{self.folder}".encode()).hexdigest()
        return locked(self.config.state_dir, f"list-{place[:DIGITS]}", empty())

    def tasks(self):
        found = map(tasks.read, self.cloud.query(self.config.task_list, tasks.KIND))
        return [task for task in found if task and task.open]

    def plan(self, op):
        found = [task for task in self.tasks() if fits(op, task)]
        if op["kind"] == "remove":
            steps = portions(found, Decimal(op["count"])) if op["counted"] else [{"href": task.href, "delta": None} for task in found]
        elif found:
            steps = [{"href": found[0].href, "delta": op["count"]}]
        else:
            steps = [{"href": f"{self.folder}walle-{op['id']}.ics", "create": True}]
        op["beyond"] = str(sum(task.item.count for task in found[len(steps) :]))
        return steps

    def write(self, step, save, send):
        """
        Args:
            step: the step this request belongs to.
            save: writes the file; called before anything is sent.
            send: makes the request and returns whether the cloud did it.

        Returns:
            What send returns.

        Raises:
            Away: no usable answer came, so nobody knows whether the cloud did it.
            Refused: the cloud did not do it.
        """
        step["sent"] = True
        save()
        try:
            done = send()
        except Refused:
            step["sent"] = False
            raise
        step["sent"] = done
        return done

    def create(self, op, step, save):
        # Exception: after a lost answer only a GET tells a cloud that refuses everything from one that refuses this entry.
        there = self.cloud.get(step["href"]) if step.get("sent") else None
        step["left"] = op["count"]
        if there is None:
            uid = f"walle-{op['id']}"
            data = tasks.rewrite(op["restore"], item_of(op), op["id"], uid) if op["restore"] else tasks.fresh(item_of(op), op["id"], uid)
            self.write(step, save, lambda: self.cloud.create(step["href"], data))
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
            if step.get("sent") and (known := arrived(op, step, task)) is not False:
                step["unsure"] = known is None
                return True
            if not fits(op, task):
                step.pop("taken", None)
                return op["kind"] == "remove"
            left = after(task, step["delta"])
            step.update(left=str(left), seen={"etag": task.etag, "mark": task.mark})
            if op["kind"] == "remove":
                step["taken"] = taken(task, task.item.count - left)
            if self.write(step, save, partial(self.replace, task, left, op)):
                return True
        raise Away("The list changes too fast right now.")

    def replace(self, task, left, op):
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
            return Refused(NO_LOGIN, "The cloud refuses the login of walle, or still blocks it after wrong tries.")
        return error

    def flush(self, state, save):
        """
        Args:
            state: content of the file.
            save: writes the file.

        Returns:
            None when everything was tried, else the error that stopped it. What the cloud does not take stays in the queue.
        """
        queue, index, held = state["queue"], 0, set()
        while index < len(queue):
            op = queue[index]
            # Exception: later changes of the same thing would come out in the wrong order.
            if op["name"].casefold() in held:
                index += 1
                continue
            try:
                self.apply(op, lambda: save(state))
            except Unreadable:
                op["refused"] = True
                if (op["restore"] or not op["undo"]) and not any(step.get("sent") for step in op["steps"]):
                    op["steps"] = None
                held.add(op["name"].casefold())
                index += 1
            except (Away, Refused) as error:
                told = self.judge(state, error)
                save(state)
                return told
            else:
                state["locked_out"] = False
                self.finish(state, op, index)
            save(state)
        return None

    @staticmethod
    def finish(state, op, index):
        op["refused"] = False
        if op["instead"]:
            follow(op, [*state["history"], *state["queue"]])
        if any(step.get("unsure") for step in op["steps"]):
            state["unsure"].append(named(op))
        if op["undone"]:
            op["back"] = inverse(op)
        elif not op["undo"]:
            state["history"] = [*state["history"], op][-HISTORY:]
        state["queue"][index : index + 1] = op["back"] if op["undone"] else []

    @staticmethod
    def doubt(state, save):
        names, state["unsure"] = state["unsure"], []
        save(state)
        return f" Look at the list: nobody can tell whether this arrived: {', '.join(names)}." if names else ""

    @staticmethod
    def give_up(queue, op):
        """
        Args:
            queue: the operations that wait; what the cloud never took and nobody wants any more leaves it.
            op: a new operation.

        Returns:
            True when something left it.
        """
        def unwanted(other):
            kinds = (op["kind"], other["kind"]) == ("remove", "add")
            sent = any(step.get("sent") for step in other["steps"] or ())
            return kinds and other["refused"] and not (op["counted"] or sent) and other["name"].casefold() == op["name"].casefold()

        gone = [other for other in queue if unwanted(other)]
        for other in gone:
            queue.remove(other)
        return bool(gone)

    def request(self, kind, text):
        op = operation(kind, parse(text))
        with self.open() as (state, save):
            state["number"] += 1
            op["number"] = state["number"]
            given_up = self.give_up(state["queue"], op)
            state["queue"].append(op)
            save(state)
            trouble = self.flush(state, save)
            if op in state["history"] and not effective(op):
                state["history"].remove(op)
            fine, told = self.report(op, trouble, waiting=op in state["queue"])
            if given_up and op["steps"] is not None and not effective(op):
                fine, told = True, f"Off the list before the cloud took it: {op['name']}."
            told += self.doubt(state, save)
        return answer(fine, told)

    @staticmethod
    def report(op, trouble, *, waiting):
        """
        Args:
            op: the operation somebody asked for.
            trouble: the error that stopped the queue, or None.
            waiting: True when the operation is not done yet.

        Returns:
            True when it is done or waits for a cloud that is away, and a sentence.
        """
        item = item_of(op)
        if waiting and trouble:
            return waits(trouble, f"The change of {item}")
        if waiting:
            return False, f"The cloud does not take {item}. It waits here and is tried again; undo takes it back."
        if not effective(op):
            return False, f"There is no {item.name} on the list."
        rest = item.times(left_of(op))
        if op["kind"] == "add":
            return True, f"On the list: {rest}."
        gone = ", ".join(str(entry) for entry in merged(item_of(step["taken"]) for step in op["steps"] if step.get("taken")))
        return True, f"Off the list: {gone}; still on it: {rest}." if rest.count else f"Off the list: {gone}."

    def add(self, text):
        return self.request("add", text)

    def remove(self, text):
        return self.request("remove", text)

    def undo(self):
        with self.open() as (state, save):
            self.flush(state, save)
            op = self.last(state)
            if op in state["history"]:
                state["history"].remove(op)
                op["back"] = inverse(op)
                state["queue"].extend(op["back"])
            elif sent := [step for step in op["steps"] or () if step.get("sent")]:
                # Exception: nobody knows whether this change arrived, so it runs again first and its reverse follows from the result.
                op.update(undone=True, steps=sent)
            else:
                state["queue"].remove(op)
                save(state)
                return f"Taken back before it was sent: {item_of(op)}."
            save(state)
            trouble = self.flush(state, save)
            fine, told = self.undone(op, trouble, waiting=any(change in state["queue"] for change in (op, *op["back"])))
            told += self.doubt(state, save)
        return answer(fine, told)

    @staticmethod
    def undone(op, trouble, *, waiting):
        """
        Args:
            op: the operation that is taken back.
            trouble: the error that stopped the queue, or None.
            waiting: True when its reverse is not done yet.

        Returns:
            True when it is taken back or waits for a cloud that is away, and a sentence.
        """
        item = item_of(op)
        if waiting and trouble:
            return waits(trouble, f"Taking back {item}")
        if waiting:
            return False, f"The cloud does not take it that {item} is taken back. It waits here and is tried again."
        if not any(effective(change) for change in op["back"]):
            return False, f"There is no {item.name} left to take back."
        return True, f"Taken back: {named(op)}."

    @staticmethod
    def last(state):
        waiting = [op for op in state["queue"] if not op["undo"] and not op["undone"]]
        if not waiting and not state["history"]:
            raise DailyError("There is nothing to take back.")
        return max([*waiting, *state["history"]], key=lambda op: op["number"])

    def refresh(self):
        """
        Returns:
            The entries, the time of the copy when the cloud did not answer, the changes that wait, and the trouble or None.

        Raises:
            DailyError: there is neither an answer nor an earlier copy.
        """
        with self.open() as (state, save):
            trouble = self.flush(state, save)
            waiting = [f"{named(op)}{' (the cloud does not take it)' if op['refused'] else ''}" for op in state["queue"]]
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
        listed = f"{len(items)} on the list: {', '.join(items)}" if items else "The list is empty"
        copied = f"The copy from {at} says: {listed}" if at else listed
        text = f"{copied}; waiting: {', '.join(waiting)}." if waiting else f"{copied}."
        with self.open() as (state, save):
            text += self.doubt(state, save)
        return answer(trouble is None or isinstance(trouble, Away), f"{trouble} {text}" if trouble else text)
