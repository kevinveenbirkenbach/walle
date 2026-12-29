import time

from walle_selfcare.message import request, send
from walle_selfcare.shell import CommandError, note

LATE = 300
PATIENCE = 30
REST = 300
KEEP = 7 * 86400


class Topics:
    def __init__(self, store, message, now):
        """Args:
            store: the open value file.
            message: the table [message] of the config.
            now: Unix time.
        """
        self.store = store
        self.message = message
        self.now = now
        kept = store.get("topics")
        self.known = {} if kept is None else kept
        for topic, entry in list(self.known.items()):
            if not entry["told"] and not entry["text"] and self.ages(topic) >= KEEP:
                del self.known[topic]

    def entry(self, topic):
        """Args:
            topic: what the message is about.

        Returns:
            What is known about it, made when it is new.
        """
        new = {"told": False, "last": None, "text": None, "tried": None}
        return self.known.setdefault(topic, new)

    def ages(self, topic):
        """Args:
            topic: what the message is about.

        Returns:
            Seconds since it was last told; a clock that went back counts as long ago.
        """
        last = self.known[topic]["last"]
        if last is None or last > self.now:
            return KEEP
        return self.now - last

    def tell(self, topic, active, text):
        """Args:
            topic: what the message is about; one topic is told at most once per quiet time.
            active: True while the thing holds.
            text: what the owner reads.

        Returns:
            True when the owner gets this text now.
        """
        entry = self.entry(topic)
        quiet = self.message["quiet_minutes"] * 60
        new = active and not entry["told"] and self.ages(topic) >= quiet
        if not active:
            entry["told"] = False
        elif new:
            entry.update(told=True, text=text, at=self.now, tried=None)
        self.save()
        return new

    def once(self, topic, text, seconds):
        """Args:
            topic: a single event, or something that is told again and again while it holds.
            text: what the owner reads.
            seconds: time after the last message about it in which it is not told again.

        Returns:
            True when the owner gets this text now.
        """
        entry = self.entry(topic)
        if entry["text"] or self.ages(topic) < seconds:
            return False
        entry.update(text=text, at=self.now, tried=None)
        self.save()
        return True

    def cover(self, topic):
        """Args:
            topic: a smaller trouble that a bigger one already tells about.
        """
        self.entry(topic)["told"] = True
        self.save()

    def drop(self, topic):
        """Args:
            topic: a message that is wrong by now if it was not sent yet.
        """
        if topic in self.known:
            self.known[topic]["text"] = None
            self.save()

    def forget(self, topic):
        """Args:
            topic: a thing that is new when it happens again, even within the quiet time.
        """
        self.known.pop(topic, None)
        self.save()

    def save(self):
        self.store.put("topics", self.known)

    def text(self, topic):
        """Args:
            topic: a message that was not sent yet.

        Returns:
            What the owner would read.
        """
        return self.known[topic]["text"]

    def waits(self, topic):
        """Args:
            topic: a message that was not sent yet.

        Returns:
            True when it waits so long that somebody should hear of it another way.
        """
        return self.now - self.known[topic]["at"] >= LATE

    def rests(self, topic):
        """Args:
            topic: a message that was not sent yet.

        Returns:
            True for a while after a try that failed. Telegram knows no number of a message, so
            one it took without an answer in time would come again every minute.
        """
        tried = self.known[topic]["tried"]
        if tried is None or self.message["kind"] != "telegram":
            return False
        return 0 <= self.now - tried < REST

    def waiting(self):
        """Returns:
            Topics whose message was not sent yet, oldest first.
        """
        names = [name for name, entry in self.known.items() if entry["text"]]
        return sorted(names, key=lambda name: self.known[name]["at"])

    def deliver(self, token, ways):
        """Args:
            token: access token of the account that writes.
            ways: network ways, tried in this order.

        Returns:
            True when nothing waits any more. What a slow server leaves over goes on with
            the next run.
        """
        end = time.monotonic() + PATIENCE
        for topic in self.waiting():
            if time.monotonic() > end:
                return False
            if self.rests(topic):
                continue
            entry = self.known[topic]
            text = entry["text"]
            if self.now - entry["at"] > LATE:
                clock = time.strftime("%d.%m. %H:%M", time.localtime(entry["at"]))
                text = f"{clock}: {text}"
            number = f"walle-{entry['at']}-{topic.replace(' ', '-')}"
            if not self.post(request(self.message, token, text, number), ways):
                entry["tried"] = self.now
                self.save()
                return False
            entry.update(text=None, last=self.now)
            self.save()
        return not self.waiting()

    def post(self, config, ways):
        """Args:
            config: curl config of one message.
            ways: network ways, tried in this order.

        Returns:
            True as soon as one way took the message.
        """
        for way in ways:
            try:
                send(config, way)
                return True
            except CommandError as error:
                note(f"message over {way}: {error}")
        return False
