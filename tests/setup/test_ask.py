import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ORDER = """-----BEGIN WALLE ORDER-----
from: laptop

bring the tea
-----BEGIN SSH SIGNATURE-----
AAAA
-----END SSH SIGNATURE-----
"""
HOME = {
    "PI_HOST": "walle",
    "INSTANCE_HOST": "walle-robot",
    "PI_ADDRESS": "192.0.2.10",
    "PI_ADMIN_USER": "admin",
    "DOMAIN_PRIMARY": "walle.example",
    "HERMES_FQDN": "hermes.walle.example",
    "INCUS_REMOTE": "walle",
}


class AskTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "curl").symlink_to(HERE / "curl_stub.sh")
        for name in ("auth.header", "ca.crt"):
            (self.folder / name).write_text("invented\n", encoding="utf-8")

    def ask(self, message):
        """Args:
            message: text for walle.

        Returns:
            What walle got and what stands in the log.
        """
        paper, request = self.folder / "message.txt", self.folder / "request.json"
        paper.write_bytes(message.encode())
        example = (ROOT / "inventory/config.env.example").read_text(encoding="utf-8")
        names = [line.partition("=")[0] for line in example.splitlines() if line[:1].isalpha()]
        given = {"HERMES_CLIENT_DIR": self.folder, "LOG_DIR": self.folder, "STUB_REQUEST": request}
        subprocess.run(
            ["bash", ROOT / "scripts/host/ask.sh", paper, "tea"],
            env=os.environ
            | dict.fromkeys(names, "unused")
            | HOME
            | {name: str(value) for name, value in given.items()}
            | {"PATH": f"{self.folder}:{os.environ['PATH']}"},
            capture_output=True,
            check=True,
            timeout=60,
        )
        sent = json.loads(request.read_text(encoding="utf-8"))["input"]
        return sent, (self.folder / "ask.log").read_text(encoding="utf-8")

    def test_the_log_holds_the_message_and_the_answer(self):
        sent, log = self.ask("Good morning\n")
        self.assertEqual(sent, "Good morning\n")
        self.assertIn("Good morning", log)
        self.assertIn("I read it", log)

    def test_a_signed_order_reaches_walle_but_not_the_log(self):
        whole = f"Hello\n{ORDER}Bye\n"
        cut = whole.partition("-----END")[0]
        early = whole.replace("from: laptop", "-----END SSH SIGNATURE-----\nfrom: laptop")
        messages = (whole, "Bye"), (whole.replace("\n", "\r\n"), "Bye"), (cut, "Hello"), (early, "Bye"), (whole + cut, "Bye")
        for message, kept in messages:
            with self.subTest(message[-9:]):
                (self.folder / "ask.log").unlink(missing_ok=True)
                sent, log = self.ask(message)
                self.assertEqual(sent, message)
                for word in ("Hello", "[a signed order]", kept, "I read it"):
                    self.assertIn(word, log)
                for word in ("bring the tea", "AAAA", "from: laptop"):
                    self.assertNotIn(word, log)


if __name__ == "__main__":
    unittest.main()
