import io
import os
import pty
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock
from pathlib import Path

from homedisk import __main__ as tool
from homedisk.host import RefusedError

ROOT = Path(__file__).resolve().parents[3]


PROGRAMS = Path(__file__).parent / "programs"


class TerminalTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(ROOT / "scripts", self.root / "walle" / "scripts")
        shutil.copy(
            ROOT / "inventory/config.env.example", self.root / "walle" / "config.env"
        )
        self.called = self.root / "ssh was called"
        ssh = self.root / "bin" / "ssh"
        ssh.parent.mkdir()
        shutil.copy(PROGRAMS / "touch_called.sh", ssh)
        ssh.chmod(0o755)

    def test_without_a_terminal_the_pi_is_not_even_called(self):
        script = self.root / "walle" / "scripts" / "pi" / "terminal.sh"
        path = f"{self.root / 'bin'}:{os.environ['PATH']}"
        place = {**os.environ, "PATH": path, "XDG_RUNTIME_DIR": str(self.root), "CALLED": str(self.called)}
        for action in (["look"], ["prepare", "BIG"], ["adopt", "BIG"]):
            with self.subTest(action=action):
                done = subprocess.run(
                    ["bash", str(script), "homedisk", *action],
                    env=place,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=False,
                )
                self.assertNotEqual(done.returncode, 0)
                self.assertFalse(self.called.exists())
                [said] = done.stderr.decode().splitlines()
                self.assertIn("terminal", said)

    def on_the_pi(self, ssh, **environment):
        """
        Args:
            ssh: shell lines in place of ssh, with the remote command in $last.
            environment: variables of the Pi.

        Returns:
            The exit status of terminal.sh, run in a terminal of its own.
        """
        programs = self.root / "bin"
        first = '#!/bin/bash\nlast="${!#}"\n'
        (programs / "ssh").write_text(first + ssh, encoding="utf-8")
        shutil.copy(PROGRAMS / "sudo_pwd.sh", programs / "sudo")
        (programs / "sudo").chmod(0o755)
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        done = subprocess.run(
            ["bash", str(self.root / "walle/scripts/pi/terminal.sh"), "homedisk", "x"],
            env={
                **os.environ,
                "PATH": f"{programs}:{os.environ['PATH']}",
                "XDG_RUNTIME_DIR": str(self.root),
                "CALLED": str(self.called),
                **environment,
            },
            stdin=slave,
            stdout=slave,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        os.close(slave)
        return done.returncode

    def test_only_the_folder_of_this_run_is_removed(self):
        for name in ("data", "data files"):
            (self.root / name).mkdir()
            (self.root / name / "mine").touch()
        status = self.on_the_pi('sh -c "$last"', TMPDIR=str(self.root / "data files"))
        self.assertEqual(status, 0)
        self.assertFalse(Path(self.called.read_text().strip()).exists())
        for name in ("data", "data files"):
            self.assertEqual(
                list((self.root / name).iterdir()), [self.root / name / "mine"]
            )

    def test_an_answer_that_is_no_folder_of_ours_runs_nothing(self):
        ran = self.root / "ran"
        temporary = Path("/", "tmp")
        ours = temporary / "homedisk.abcdefghij"
        for answer in (
            "",
            "/",
            str(temporary),
            f"{temporary}/homedisk.a b",
            f"{ours}/..",
            f"{ours}; touch '{ran}'",
            f"Welcome\n{ours}",
        ):
            ssh = f"""
                case "$last" in
                  *mktemp*) cat >/dev/null; printf %s {shlex.quote(answer)} ;;
                  true) ;;
                  *) touch '{ran}' ;;
                esac
            """
            with self.subTest(answer=answer):
                self.assertNotEqual(self.on_the_pi(ssh), 0)
                self.assertFalse(ran.exists())

    def python(self, code, **options):
        return subprocess.Popen(
            [sys.executable, "-B", "-c", textwrap.dedent(code)],
            cwd=ROOT / "scripts" / "pi",
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            **options,
        )

    def test_a_second_signal_does_not_stop_the_closing(self):
        tool = self.python("""
            import os, signal
            from homedisk import __main__ as tool
            signal.signal(signal.SIGINT, tool.stop)
            try:
                os.kill(os.getpid(), signal.SIGINT)
            finally:
                for number in tool.STOPS:
                    os.kill(os.getpid(), number)
                print("closed")
        """)
        self.assertEqual(tool.communicate()[0], b"closed\n")

    def test_a_first_signal_waits_until_the_disk_is_closed(self):
        tool = self.python(
            """
            import subprocess
            from homedisk.host import undisturbed
            with undisturbed():
                print("closing", flush=True)
                done = subprocess.run(["sleep", "1"])
                print("closed", done.returncode, flush=True)
            print("went on")
            """,
            start_new_session=True,
        )
        self.assertEqual(tool.stdout.readline(), b"closing\n")
        os.killpg(tool.pid, signal.SIGINT)
        self.assertEqual(tool.communicate()[0], b"closed 0\n")

    def test_a_program_that_lifts_the_block_is_not_stopped_either(self):
        tool = self.python(
            """
            import sys
            from homedisk.host import attempt, undisturbed
            program = (
                "import os, signal; "
                "signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGINT]); "
                "os.killpg(os.getpgid(os.getppid()), signal.SIGINT)"
            )
            with undisturbed():
                done = attempt([sys.executable, "-c", program])
                print("opened", done.returncode, flush=True)
            print("went on")
            """,
            start_new_session=True,
        )
        self.assertEqual(tool.communicate()[0], b"opened 0\n")

    def test_an_early_enter_does_not_hide_the_passphrase(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        os.write(master, b"\n")
        tool = self.python(
            """
            from homedisk.prepare import show_once
            show_once("aa-bb")
            print("gone", flush=True)
            """,
            stdin=slave,
        )
        os.close(slave)
        with self.assertRaises(subprocess.TimeoutExpired):
            tool.wait(timeout=2)
        os.write(master, b"\n")
        shown = tool.communicate(timeout=10)[0]
        self.assertLess(shown.index(b"aa-bb"), shown.index(b"gone"))

    def run_main(self, terminal, **patches):
        """
        Args:
            terminal: whether the owner sits in front of it.
            patches: stand-ins for functions of the tool, by their name.

        Returns:
            The exit status and what the tool said on its standard error.
        """
        errors = io.StringIO()
        with (
            unittest.mock.patch.multiple(tool, **patches),
            unittest.mock.patch.object(tool.signal, "signal"),
            unittest.mock.patch("sys.stdin", unittest.mock.Mock(isatty=lambda: terminal)),
            unittest.mock.patch("sys.stdout", unittest.mock.Mock(isatty=lambda: terminal)),
            unittest.mock.patch("sys.stderr", errors),
        ):
            return tool.main(), errors.getvalue()

    def test_the_tool_itself_refuses_a_run_without_a_terminal(self):
        lock, command = unittest.mock.MagicMock(), unittest.mock.Mock()
        status, errors = self.run_main(False, lock=lock, command=command)
        self.assertEqual(status, 1)
        [said] = errors.splitlines()
        self.assertIn("terminal", said)
        lock.assert_not_called()
        command.assert_not_called()
        self.assertEqual(self.run_main(True, lock=lock, command=command)[0], 0)
        command.assert_called_once()

    def test_a_refusal_cannot_steer_the_terminal(self):
        command = unittest.mock.Mock(side_effect=RefusedError("no \x1b]0;title\x07 disk"))
        status, errors = self.run_main(True, lock=unittest.mock.MagicMock(), command=command)
        self.assertEqual(status, 1)
        self.assertIn("title", errors)
        self.assertNotIn("\x1b", errors)


if __name__ == "__main__":
    unittest.main()
