import os
import subprocess
from pathlib import Path


class VaultError(Exception):
    pass


class Settings:
    def __init__(self, env):
        """Args:
            env: the settings of the vault.
        """
        self.path = Path(env["HERMES_VAULT_PATH"])
        self.key = Path(env["HERMES_VAULT_BOOTSTRAP"]).read_text(encoding="utf-8").strip()


class Vault:
    """Args:
        settings: where the KeePass file lies and what opens it.
    """

    def __init__(self, settings):
        self.settings = settings

    def keepass(self, job, *more, lines=()):
        given = "\n".join([self.settings.key, *lines, ""])
        around = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "HOME": "/root"}
        done = subprocess.run(
            ["keepassxc-cli", job, "--quiet", str(self.settings.path), *more],
            input=given,
            capture_output=True,
            text=True,
            env=around,
            check=False,
        )
        if done.returncode != 0:
            raise VaultError(done.stderr.strip())
        return done.stdout.rstrip("\n")

    def secret(self, entry):
        if Path("/practice/vault-is-down").exists():
            raise VaultError("the cloud does not answer")
        return self.keepass("show", "--attributes", "Password", "--show-protected", entry)

    def set_secrets(self, _actor, values):
        for entry, value in values.items():
            folder = entry.rpartition("/")[0]
            try:
                self.keepass("mkdir", folder)
            except VaultError:
                pass
            try:
                self.keepass("add", "--password-prompt", entry, lines=[value])
            except VaultError:
                self.keepass("edit", "--password-prompt", entry, lines=[value])
