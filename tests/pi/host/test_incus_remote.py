import unittest

from tests.pi.host._control_host import ControlHost

GREEN = "walle : ok=1 changed=0 unreachable=0 failed=0\n"
OTHERS = "walle2,https://192.0.2.4:8443\n"


class IncusRemote(ControlHost):
    def setUp(self):
        super().setUp()
        (self.root / "logs" / "deploy-walle.log").write_text(GREEN, encoding="utf-8")
        for name in ("ansible", "ssh"):
            self.program(name, "../_box_stub.py")
        self.program("incus", "_remotes_stub.py")
        self.remotes = self.root / "remotes"
        self.settings |= {
            "ANSIBLE_BIN": "ansible",
            "STUB_LOG": str(self.root / "calls.log"),
            "STUB_REMOTES": str(self.remotes),
        }
        self.address = f"unix://{self.root}/walle-incus-walle.sock"

    def test_the_remote_leads_to_the_socket_of_the_tunnel_whatever_it_was_before(self):
        for name in ("walle", "walle (current)"):
            for before in ("", f"{name},unix:///run/old.sock\n", f"{name},{self.address}\n"):
                with self.subTest(name=name, before=before):
                    self.remotes.write_text(OTHERS + before, encoding="utf-8")
                    done = self.call("host/incus-remote")
                    self.assertEqual(done.returncode, 0, done.stderr)
                    after = f"{name if before else 'walle'},{self.address}\n"
                    self.assertEqual(self.remotes.read_text(encoding="utf-8"), OTHERS + after)

    def test_a_new_address_is_said_in_one_line_with_the_old_one(self):
        self.remotes.write_text("walle,unix:///run/old.sock\n", encoding="utf-8")
        for lines in (1, 0):
            with self.subTest(lines):
                shown = self.call("host/incus-remote").stdout.splitlines()
                both = [line for line in shown if "unix:///run/old.sock" in line and self.address in line]
                self.assertEqual(len(both), lines)


if __name__ == "__main__":
    unittest.main()
