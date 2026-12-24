import json

from walle_selfcare.message import EVERY_WAY, reaches
from walle_selfcare.pi import sensors
from walle_selfcare.shell import CommandError, note, run

FINE, ROUTER, HOME, OUTSIDE = "ok", "router", "home", "outside"
SECOND = "second machine"
ALIAS = "walle-lookout"
LOST_SIGNS = 3
SECONDS = 25


def answers(host):
    """Args:
        host: address or name in the home network.

    Returns:
        True when it answers one ping within two seconds.
    """
    try:
        run(["ping", "-n", "-q", "-c", "1", "-W", "2", host], 5, "")
        return True
    except CommandError:
        return False


def home_router(root, table):
    """Args:
        root: / or a folder with stand-in files.
        table: the table [network] of the config.

    Returns:
        Address of the home router, or None. When nobody named it, the first station of the
        way out counts; with a second way out that could be somebody else.
    """
    return table["router"] if table["router"] else sensors.gateway(root)


def verdict(root, table, lost, server):
    """Args:
        root: / or a folder with stand-in files.
        table: the table [network] of the config.
        lost: how many signs in a row did not reach the second machine.
        server: address the messages go to.

    Returns:
        FINE, ROUTER when the router is gone, HOME when it answers but none of the other
        devices does, OUTSIDE when the way out is closed, SECOND when only that machine is
        gone.
    """
    router, peers = home_router(root, table), table["peers"]
    if router is None or not answers(router):
        return ROUTER
    if peers and not any(answers(peer) for peer in peers):
        return HOME
    if lost < LOST_SIGNS:
        return FINE
    return SECOND if reaches(server) else OUTSIDE


def send_sign(etc, config, sign):
    """Args:
        etc: folder with sign_key and known_hosts.
        config: checked config of the Pi.
        sign: what the second machine learns.

    Returns:
        True when it took the sign over one of the ways.
    """
    command = ["ssh", "-T", "-F", "/dev/null", "-i", str(etc / "sign_key")]
    command += ["-p", str(config["sign"]["port"])]
    for option in (
        "BatchMode=yes",
        "IdentitiesOnly=yes",
        "StrictHostKeyChecking=yes",
        f"UserKnownHostsFile={etc / 'known_hosts'}",
        f"HostKeyAlias={ALIAS}",
        "ConnectTimeout=10",
        "ServerAliveInterval=5",
        "ServerAliveCountMax=2",
    ):
        command += ["-o", option]
    for way in config["network"]["ways"]:
        bind = [] if way == EVERY_WAY else ["-o", f"BindInterface={way}"]
        try:
            run([*command, *bind, config["sign"]["target"]], SECONDS, json.dumps(sign))
            return True
        except CommandError as error:
            note(f"sign of life over {way}: {error}")
    return False
