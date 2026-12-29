import sys

sys.path.insert(0, "/practice")
from credential_store import Settings, Vault

vault = Vault(Settings({"HERMES_VAULT_PATH": "/cloud/walle.kdbx", "HERMES_VAULT_BOOTSTRAP": "/practice/vault.key"}))
vault.set_secrets("play", {f"Wallet/practice-{sys.argv[1]}-words": sys.stdin.read()})
