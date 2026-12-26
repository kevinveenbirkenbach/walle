import fcntl
import json
import os
import signal

PROGRAM = "/usr/bin/chromium"
WORDS = (
    "--headless=new",
    "--no-sandbox",
    "--no-first-run",
    "--disable-extensions",
    "--disable-background-networking",
    "--hide-scrollbars",
    "--force-color-profile=srgb",
    "--ignore-gpu-blocklist",
    "--use-angle=gl-egl",
    "--user-data-dir=/tmp/browser",
    "--remote-debugging-pipe",
)
BROWSER_READS, BROWSER_WRITES = 3, 4
ABOVE = 10


class PageError(Exception):
    pass


def high(number):
    """Args:
        number: a file number that may be one of those the browser wants for itself.

    Returns:
        A copy of it that is out of the way.
    """
    copy = fcntl.fcntl(number, fcntl.F_DUPFD_CLOEXEC, ABOVE)
    os.close(number)
    return copy


class Browser:
    def __init__(self, width, height):
        """Args:
            width: of the picture in points.
            height: of the picture in points.
        """
        theirs_in, self.orders = map(high, os.pipe())
        self.answers, theirs_out = map(high, os.pipe())
        self.held, self.number, self.session = b"", 0, None
        quiet = [(os.POSIX_SPAWN_OPEN, each, os.devnull, os.O_RDWR, 0) for each in (0, 1, 2)]
        pipes = [(os.POSIX_SPAWN_DUP2, theirs_in, BROWSER_READS), (os.POSIX_SPAWN_DUP2, theirs_out, BROWSER_WRITES)]
        words = [PROGRAM, *WORDS, f"--window-size={width},{height}", "about:blank"]
        self.process = os.posix_spawn(PROGRAM, words, os.environ, file_actions=quiet + pipes)
        os.close(theirs_in)
        os.close(theirs_out)
        page = self.order("Target.createTarget", url="about:blank")["targetId"]
        self.session = self.order("Target.attachToTarget", targetId=page, flatten=True)["sessionId"]
        self.order(
            "Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False
        )

    def close(self):
        os.kill(self.process, signal.SIGKILL)
        os.waitpid(self.process, 0)

    def _message(self):
        while b"\0" not in self.held:
            more = os.read(self.answers, 1 << 20)
            if not more:
                raise PageError("the browser ended")
            self.held += more
        message, _, self.held = self.held.partition(b"\0")
        return json.loads(message)

    def order(self, method, **values):
        """Args:
            method: the name of the order in the protocol of the browser.
            values: what belongs to it.

        Returns:
            The answer.
        """
        self.number += 1
        words = {"id": self.number, "method": method, "params": values}
        if self.session:
            words["sessionId"] = self.session
        left = json.dumps(words).encode() + b"\0"
        while left:
            left = left[os.write(self.orders, left) :]
        while (answer := self._message()).get("id") != self.number:
            pass
        if "error" in answer:
            raise PageError(answer["error"]["message"])
        return answer["result"]

    def ask(self, sentence):
        """Args:
            sentence: one expression for the page; a promise is waited for.

        Returns:
            Its value.
        """
        answer = self.order("Runtime.evaluate", expression=sentence, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in answer:
            said = answer["exceptionDetails"]
            said |= said["exception"] if "exception" in said else {}
            raise PageError(next(str(said[each]) for each in ("description", "value", "text") if each in said))
        return answer["result"].get("value")
