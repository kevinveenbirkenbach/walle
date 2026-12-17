from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

TOOL_NAME = "browser_vault_sync"
TOOLSET = "infinito_vault"
ACTIONS = ("sync", "register")
STORE_PATH = "INFINITO_VAULT_STORE"


def _load(name: str, path: Path) -> object:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _sync_module() -> object:
    return _load("vault_mirror_sync", Path(__file__).with_name("browser_sync.py"))


def _credential_store() -> object:
    path = os.environ.get(STORE_PATH) or str(
        Path(__file__).resolve().parent.parent / "infinito-vault" / "credential_store.py"
    )
    return _load("infinito_credential_store", Path(path))


def handle(args: dict, vault_factory=None, store_factory=None) -> str:
    """Args:
        args: the tool call arguments of the agent.
        vault_factory: builds the KeePass vault; the environment's by default.
        store_factory: builds the browser vault; the profile's by default.

    Returns:
        The JSON answer. It never carries a password or a TOTP seed.
    """
    try:
        sync = _sync_module()
        action = args.get("action")
        entry = str(args.get("entry") or "")
        if action not in ACTIONS or not entry:
            raise ValueError(f"needs an action ({', '.join(ACTIONS)}) and an entry")
        if vault_factory is None:
            store = _credential_store()
            vault = store.Vault(store.Settings(dict(os.environ)))
        else:
            vault = vault_factory()
        extra = {} if store_factory is None else {"store_factory": store_factory}
        if action == "sync":
            return json.dumps(sync.mirror(vault, entry, **extra))
        length = int(args.get("length") or 32)
        return json.dumps(
            sync.register(
                vault,
                entry,
                str(args.get("username") or ""),
                str(args.get("url") or ""),
                length,
                **extra,
            )
        )
    except Exception as error:  # noqa: BLE001 - the tool answers, it never raises
        return json.dumps({"error": f"{type(error).__name__}: {error}"})


SCHEMA = {
    "description": (
        "Makes a KeePass login usable by the browser vault. sync: mirror an existing KeePass entry "
        "(needs a user name and URL) and get its handle. register: generate a password, store it in "
        "KeePass and mirror it, for a new account. Fill the form with browser_vault_fill; "
        "the password and TOTP seed never appear in an answer."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "entry": {"type": "string", "description": "KeePass entry path, e.g. Accounts/microblog"},
            "username": {"type": "string"},
            "url": {"type": "string"},
            "length": {"type": "integer", "minimum": 16, "maximum": 128},
        },
        "required": ["action", "entry"],
    },
}


def register(ctx: object) -> None:
    """Args:
    ctx: the Hermes plugin context.
    """
    ctx.register_tool(
        name=TOOL_NAME,
        toolset=TOOLSET,
        schema=SCHEMA,
        handler=handle,
        description=SCHEMA["description"],
    )
