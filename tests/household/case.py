import contextlib
import io
import json
import os
import tempfile
from unittest import TestCase, mock

from daily_life import __main__ as program

from . import cloud


class ProgramCase(TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.cloud = self.enterContext(cloud.running(folder))
        environ = {"WALLE_CLOUD_URL": self.cloud.url, "WALLE_CLOUD_USER": cloud.USER, "WALLE_CLOUD_APP_PASSWORD": cloud.PASSWORD}
        self.enterContext(mock.patch.dict(os.environ, environ))

    def call(self, *arguments):
        """
        Args:
            arguments: words after daily-life.

        Returns:
            Exit code, standard output and standard error.
        """
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            try:
                code = program.main(["--config", str(self.cloud.config), *arguments])
            except SystemExit as stop:
                code = stop.code
        return code, output.getvalue(), errors.getvalue()

    def works(self, *arguments):
        code, output, errors = self.call(*arguments)
        self.assertEqual(0, code, errors)
        return output

    def fails(self, *arguments):
        code, output, errors = self.call(*arguments)
        self.assertEqual(1, code, output)
        self.assertEqual("", output)
        self.assertEqual(1, errors.count("\n"), errors)
        return errors

    def waiting(self):
        states = (self.cloud.config.parent / "state").glob("list-*.json")
        return sum(len(json.loads(state.read_text(encoding="utf-8"))["queue"]) for state in states)

    def votes(self, voter, choice):
        """
        Args:
            voter: name of the voter.
            choice: number or name of the choice.

        Returns:
            Exit code, standard output and standard error.
        """
        with mock.patch("sys.stdin", io.StringIO(f"{voter}\n{choice}\n")):
            return self.call("vote", "add")

    def json(self, *arguments):
        return json.loads(self.works(*arguments))
