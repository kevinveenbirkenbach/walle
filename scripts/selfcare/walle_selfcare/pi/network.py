import json

from walle_selfcare.message import EVERY_WAY
from walle_selfcare.pi import sensors
from walle_selfcare.shell import CommandError, note, run

FINE, ROUTER, HOME, OUTSIDE = "ok", "router", "home", "outside"
ALIAS = "walle-lookout"
LOST_AFTER = 900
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


def verdict(root, peers, heard, now):
    """Args:
        root: / or a folder with stand-in files.
        peers: other devices of the home that are always on.
        heard: Unix time the second machine last took a sign, or None for never.
        now: Unix time.

    Returns:
        FINE, ROUTER when the router is gone, HOME when it answers but carries nobody
        else, OUTSIDE when only the way to the second machine is closed.
    """
    router = sensors.gateway(root)
    if router is None or not answers(router):
        return ROUTER
    if peers and not any(answers(peer) for peer in peers):
        return HOME
    if heard is not None and now - heard > LOST_AFTER:
        return OUTSIDE
    return FINE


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
