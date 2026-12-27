import json
import os
import sys

NOTHING = "none"
BANK = "127.0.0.1:14038"
DOOR = "/opt/data/skills/charter/walle-account-manage/walle-wallet-use/scripts/vault_door.py"
STORE = "/opt/data/plugins/infinito-vault/credential_store.py"
IN_HERMES = ("docker", "exec", "-i", "hermes")
AS_HERMES = ("docker", "exec", "-i", "--user", "hermes", "hermes")
COINS = {
    "practice": {"bitcoin": ("signet", 1), "handshake": ("regtest", 1)},
    "real": {"bitcoin": ("mainnet", 3), "handshake": ("main", 3)},
}


def given(name):
    """Args:
        name: a setting of config.env.

    Returns:
        Its value, or None when it says none.
    """
    value = os.environ[name]
    return None if value == NOTHING else value


def needed(name):
    """Args:
        name: a setting of config.env that the wallet cannot do without.

    Returns:
        Its value.
    """
    value = given(name)
    if value is None:
        sys.exit(f"{name} is none, so the wallet cannot be set up. Write its value into config.env; docs/guide/wallet.md says which.")
    return value


def owner_key():
    """Returns:
        The public key of the owner, or none when there is no key yet.
    """
    key = os.environ["WALLET_OWNER_KEY"]
    if key != NOTHING and not key.startswith("age1"):
        sys.exit("WALLET_OWNER_KEY must be the line that starts with age1. If the secret line stood there, throw that key away and make a new one.")
    return key


def servers(stage):
    if stage == "practice":
        return {"bitcoin": None, "handshake": BANK}
    return {"bitcoin": given("WALLET_BITCOIN_SERVER"), "handshake": given("WALLET_HANDSHAKE_NODE")}


def settings(stage, shared):
    """Args:
        stage: practice or real.
        shared: the folder in the box for the sealed copies.

    Returns:
        The settings of the wallet in the box.
    """
    found = servers(stage)
    coins = {
        coin: {
            "network": network,
            "server": found[coin],
            "confirmations": blocks,
            "a_day": os.environ[f"WALLET_{coin.upper()}_A_DAY"],
        }
        for coin, (network, blocks) in COINS[stage].items()
    }
    return {
        "stage": stage,
        "state": f"/var/lib/walle-wallet/{stage}",
        "run": "/run/walle-wallet",
        "account": "walle-wallet",
        "owner_key": owner_key(),
        "owners": needed("WALLET_OWNERS").split(),
        "shared": shared,
        "tell": [*AS_HERMES, "hermes", "send", "--quiet", "--to", needed("WALLET_CHAT")],
        "vault": [*IN_HERMES, "python3", "-I", DOOR, STORE],
        "tor": given("WALLET_TOR"),
        "vpn_mark": "/run/walle-vpn",
        "lightning_most": os.environ["WALLET_LIGHTNING_MOST"],
        **coins,
    }


if __name__ == "__main__":
    print(json.dumps(settings(*sys.argv[1:])))
