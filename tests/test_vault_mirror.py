import importlib.util
import json
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "inner" / "plugins" / "vault-mirror"
PASSWORD = "S3cret-Passw0rd-DO-NOT-LEAK"
SEED = "JBSWY3DPEHPK3PXP"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, PLUGIN / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sync = load("vm_sync", "browser_sync.py")
plugin = load("vm_plugin", "__init__.py")


@dataclass
class Meta:
    id: str
    label: str
    origin: str
    has_otp: bool


class FakeVault:
    def __init__(self, entries=None):
        self.entries = entries or {}
        self.added = []

    def show(self, entry):
        return dict(self.entries[entry]["fields"])

    def secret(self, entry):
        return self.entries[entry]["password"]

    def _read(self, *args):
        entry = self.entries[args[-1]]
        if "otp" not in args or not entry.get("otp"):
            raise RuntimeError("no otp")
        return entry["otp"] + "\n"

    def add(self, entry, username="", url="", notes="", length=32):
        self.added.append((entry, length))
        self.entries[entry] = {
            "fields": {"UserName": username, "URL": url},
            "password": PASSWORD,
        }


class FakeStore:
    def __init__(self):
        self.items = {}

    def list_items(self):
        return [Meta(i, r["label"], r["origin"], "otp_secret" in r["secret"]) for i, r in self.items.items()]

    def add_item(self, kind, label, secret, origin=None):
        item_id = f"vault_{len(self.items) + 1}"
        self.items[item_id] = {"kind": kind, "label": label, "secret": dict(secret), "origin": origin}
        return Meta(item_id, label, origin, "otp_secret" in secret)

    def remove_item(self, item_id):
        return self.items.pop(item_id, None) is not None


def entry(otp=None, user="walle@veen.world", url="https://microblog.veen.world"):
    return {"fields": {"UserName": user, "URL": url}, "password": PASSWORD, "otp": otp}


class MirrorTest(unittest.TestCase):
    def test_sync_adds_login_with_exact_origin_and_otp(self):
        vault, store = FakeVault({"Accounts/microblog": entry(otp=SEED)}), FakeStore()
        out = sync.mirror(vault, "Accounts/microblog", lambda: store)
        self.assertEqual(out["result"], "added")
        stored = store.items[out["handle"]]
        self.assertEqual(stored["origin"], "https://microblog.veen.world")
        self.assertEqual(stored["secret"]["identifier_type"], "email")
        self.assertEqual(stored["secret"]["otp_secret"], SEED)
        self.assertTrue(out["has_otp"])

    def test_sync_is_idempotent_and_updates(self):
        vault, store = FakeVault({"A/x": entry()}), FakeStore()
        first = sync.mirror(vault, "A/x", lambda: store)
        second = sync.mirror(vault, "A/x", lambda: store)
        self.assertEqual((first["result"], second["result"]), ("added", "updated"))
        self.assertEqual(len(store.items), 1)

    def test_username_without_at_is_a_username(self):
        vault, store = FakeVault({"A/x": entry(user="walle")}), FakeStore()
        out = sync.mirror(vault, "A/x", lambda: store)
        self.assertEqual(store.items[out["handle"]]["secret"]["identifier_type"], "username")

    def test_entry_without_url_is_refused(self):
        vault = FakeVault({"A/x": entry(url="")})
        with self.assertRaises(ValueError):
            sync.mirror(vault, "A/x", lambda: FakeStore())

    def test_register_generates_stores_and_mirrors(self):
        vault, store = FakeVault(), FakeStore()
        out = sync.register(vault, "Accounts/pictures", "walle@veen.world", "https://pictures.veen.world", 40, lambda: store)
        self.assertEqual(vault.added, [("Accounts/pictures", 40)])
        self.assertEqual(out["origin"], "https://pictures.veen.world")

    def test_old_hermes_without_browser_vault_gives_clear_error(self):
        def missing():
            raise ImportError("agent.vault_store")

        with self.assertRaises(ValueError) as caught:
            sync.mirror(FakeVault({"A/x": entry()}), "A/x", missing)
        self.assertIn("1.0", str(caught.exception))


class ToolTest(unittest.TestCase):
    def call(self, args, vault=None, store=None):
        vault = vault or FakeVault({"A/x": entry(otp=SEED)})
        store = store or FakeStore()
        return plugin.handle(args, lambda: vault, lambda: store)

    def test_answers_never_contain_password_or_seed(self):
        for args in (
            {"action": "sync", "entry": "A/x"},
            {"action": "register", "entry": "A/new", "username": "w@veen.world", "url": "https://webmail.veen.world"},
        ):
            answer = self.call(args)
            self.assertNotIn(PASSWORD, answer)
            self.assertNotIn(SEED, answer)
            self.assertNotIn("error", json.loads(answer), answer)

    def test_errors_are_answers_and_leak_nothing(self):
        answer = self.call({"action": "sync", "entry": "Missing/entry"})
        self.assertIn("error", json.loads(answer))
        self.assertNotIn(PASSWORD, answer)

    def test_unknown_action_is_refused(self):
        self.assertIn("error", json.loads(self.call({"action": "show", "entry": "A/x"})))

    def test_schema_has_no_secret_parameters(self):
        props = plugin.SCHEMA["parameters"]["properties"]
        self.assertFalse({"password", "secret", "otp", "seed"} & set(props))

    def test_register_hook_registers_one_tool(self):
        seen = []

        class Ctx:
            def register_tool(self, **kwargs):
                seen.append(kwargs["name"])

        plugin.register(Ctx())
        self.assertEqual(seen, ["browser_vault_sync"])


class RealStoreTest(unittest.TestCase):
    """Runs against the real Hermes VaultStore when Hermes is importable (>= 1.0)."""

    def test_mirror_twice_keeps_one_item(self):
        try:
            import os
            import tempfile

            tmp = tempfile.mkdtemp()
            os.environ["HERMES_HOME"] = tmp
            from agent.vault_store import VaultStore
        except ImportError:
            self.skipTest("Hermes is not importable here")
        store = VaultStore(base_dir=Path(tmp))
        vault = FakeVault({"A/x": entry(otp=SEED)})
        first = sync.mirror(vault, "A/x", lambda: store)
        second = sync.mirror(vault, "A/x", lambda: store)
        self.assertEqual((first["result"], second["result"]), ("added", "updated"))
        self.assertEqual(len(store.list_items()), 1)
        self.assertNotIn(PASSWORD, json.dumps(second))


class StructureTest(unittest.TestCase):
    def test_manifest_and_files_exist(self):
        for name in ("plugin.yaml", "__init__.py", "browser_sync.py"):
            self.assertTrue((PLUGIN / name).is_file(), name)
        self.assertIn("name: vault-mirror", (PLUGIN / "plugin.yaml").read_text())

    def test_sources_never_print_or_log_secrets(self):
        for name in ("__init__.py", "browser_sync.py"):
            text = (PLUGIN / name).read_text()
            for banned in ("print(", "logging", "logger"):
                self.assertNotIn(banned, text, f"{name} uses {banned}")


if __name__ == "__main__":
    unittest.main()
