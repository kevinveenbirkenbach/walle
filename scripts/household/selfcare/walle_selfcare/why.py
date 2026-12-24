import json
import re
import time
from itertools import groupby, pairwise

from walle_selfcare.shell import CommandError, note, run

HEAT, VOLTAGE, POWER, CRASH, PLANNED, NETWORK, UNKNOWN = (
    "heat",
    "voltage",
    "power cut",
    "crash",
    "planned restart",
    "network",
    "unknown",
)
POWER_ON = 0x1000
LOW_POWER, OVER_HEAT, WATCHDOG = 0x2, 0x4, 0x10
NOW_LOW = 0x1
LINES = 300
END = 600
NEAR = 600
SENDERS = [
    "_TRANSPORT=kernel",
    "+",
    "_PID=1",
    "+",
    "_SYSTEMD_UNIT=systemd-logind.service",
]
ORDERLY = re.compile(
    r"Reached target .*(Reboot|Power.?Off|Shutdown|Halt)"
    r"|The system will (reboot|power off|halt)|System is (rebooting|powering down)"
    r"|reboot: (Restarting|Power down)|Sending SIGTERM to remaining processes"
)
TOO_HOT = re.compile(
    r"thermal \S+: (\S+: )?critical temperature reached", re.IGNORECASE
)
CRASHED = re.compile(
    r"Kernel panic - not syncing|Internal error: \S|Unable to handle kernel "
    r"|watchdog: BUG: (soft|hard) lockup|watchdog: Watchdog detected hard LOCKUP"
)
VOLTS = re.compile(
    r"(hwmon \S+: )?((under-?voltage detected)|voltage normali[sz]ed)", re.IGNORECASE
)


LOST = {
    "router": "My router did not answer me while my values went on",
    "home": "My router answered but nobody else at home did while my values went on",
    "outside": "My router answered but the way out was closed while my values went on",
}


def settle(rows):
    """Args:
        rows: values in the order they were written.

    Returns:
        The same rows with true times. A Pi without a clock battery starts with an old time
        and corrects it later, so each start counts back from its last known time.
    """
    begin = {row["boot"]: row["at"] - row["up"] for row in rows}
    return [row | {"at": begin[row["boot"]] + row["up"]} for row in rows]


def gaps(rows, minutes):
    """Args:
        rows: values with the present moment as last row, oldest first.
        minutes: shorter gaps do not count.

    Returns:
        Every time without values: start, end, the row before and the start after it.
    """
    return [
        {
            "start": before["at"],
            "end": after["at"],
            "row": before,
            "after": after["boot"],
        }
        for before, after in pairwise(rows)
        if after["at"] - before["at"] >= minutes * 60
    ]


def lonely(rows, minutes):
    """Args:
        rows: values with the present moment as last row, oldest first.
        minutes: shorter times do not count.

    Returns:
        Every time with values but without network, in the form of gaps.
    """
    found = []
    for net, group in groupby(rows, key=lambda row: row["net"] in LOST):
        times = list(group)
        long = times[-1]["at"] - times[0]["at"] >= minutes * 60
        if net and long:
            start, end = times[0]["at"], times[-1]["at"]
            found.append({"start": start, "end": end, "row": times[0], "after": None})
    return found


def silences(rows, minutes, here):
    """Args:
        rows: kept values in the order they were written.
        minutes: shorter silences do not count.
        here: the present moment with at, boot and up.

    Returns:
        Every silence, oldest first.
    """
    times = settle([*rows, here | {"net": None}])
    found = gaps(times, minutes) + lonely(times, minutes)
    return sorted(found, key=lambda silence: silence["start"])


def fell(silence):
    """Args:
        silence: one item of silences.

    Returns:
        True when a new start ended it, so he was off or hung.
    """
    return silence["after"] not in (None, silence["row"]["boot"])


def last_silence(found):
    """Args:
        found: result of silences.

    Returns:
        The last silence. Of several close together the last one with a new start counts: a
        router that needs longer than he does after a power cut is not the cause. A network
        that comes and goes is one silence.
    """
    close = [found[-1]]
    for earlier in reversed(found[:-1]):
        if close[0]["start"] - earlier["end"] > NEAR:
            break
        close.insert(0, earlier)
    falls = [silence for silence in close if fell(silence)]
    if falls:
        return falls[-1]
    lonely_ones = [silence for silence in close if silence["after"] is None]
    if close[-1]["after"] is None:
        return lonely_ones[0] | {"end": close[-1]["end"]}
    return close[-1]


def journal(boot):
    """Args:
        boot: id of a start.

    Returns:
        The last lines of kernel, systemd and logind as (seconds, sender, text).
    """
    ask = ["journalctl", "-b", boot, "-o", "json", "--no-pager", "-q"]
    ask += ["-n", str(LINES), "--output-fields=MESSAGE,_TRANSPORT", *SENDERS]
    try:
        text = run(ask, 30, "")
    except CommandError as error:
        note(f"no system log of that start: {error}")
        return []
    lines = []
    for line in text.splitlines():
        entry = json.loads(line)
        said = entry.get("MESSAGE")
        if isinstance(said, str):
            at = int(entry["__REALTIME_TIMESTAMP"]) // 1_000_000
            lines.append((at, entry.get("_TRANSPORT"), said))
    return lines


def signs(lines, felt):
    """Args:
        lines: result of journal.
        felt: Unix time of the last values before the silence; he still ran then.

    Returns:
        What the end of the log proves: heat, orderly, crash, volts. A log that ended long
        before the silence proves nothing.
    """
    end = max([felt, *(at for at, _, _ in lines[-1:])])
    late = [line for line in lines if end - line[0] <= END]
    kernel = [text for _, sender, text in late if sender == "kernel"]
    volts = [found.group(3) for found in map(VOLTS.match, kernel) if found]
    return {
        "heat": any(map(TOO_HOT.match, kernel)),
        "orderly": any(ORDERLY.match(text) for _, _, text in late),
        "crash": any(map(CRASHED.match, kernel)),
        "volts": bool(volts and volts[-1]),
    }


def bit(report, name, mask):
    """Args:
        report: reset report of a start, or None.
        name: rsts or power_reset.
        mask: the bit that counts.

    Returns:
        True when the chip set it; a report that is missing proves nothing.
    """
    return bool(report and report[name] is not None and report[name] & mask)


def farewell(goodbye, row):
    """Args:
        goodbye: his goodbye of that start, or None.
        row: the last values of it.

    Returns:
        Its cause when it followed those values at once, else None.
    """
    if goodbye and 0 <= goodbye["at"] - row["at"] < NEAR:
        return goodbye["cause"]
    return None


def judge(silence, goodbye, lines, start):
    """Args:
        silence: result of last_silence.
        goodbye: his goodbye before it, or None.
        lines: end of the system log before it.
        start: reset report of the start after it, or None.

    Returns:
        The cause and its proof. Without a proof the cause is UNKNOWN.
    """
    row = silence["row"]
    if silence["after"] is None:
        return NETWORK, LOST[row["net"]]
    if silence["after"] == row["boot"]:
        return UNKNOWN, "My computer ran on, only my watcher wrote nothing"
    seen, said = signs(lines, row["at"]), farewell(goodbye, row)
    proofs = {
        "I wrote it down before I switched myself off": (HEAT, said == "heat"),
        "The system log ends with the heat alarm of the chip": (HEAT, seen["heat"]),
        "I wrote down an orderly goodbye": (PLANNED, said is not None),
        "The system log ends with an orderly shutdown": (PLANNED, seen["orderly"]),
        "My power chip reports a reset because of heat": (
            HEAT,
            bit(start, "power_reset", OVER_HEAT),
        ),
        "My power chip reports a reset for low voltage": (
            VOLTAGE,
            bit(start, "power_reset", LOW_POWER),
        ),
        "The system log ends with a crash": (CRASH, seen["crash"]),
        "The system log says nothing about that time": (UNKNOWN, not lines),
        "The voltage was too low when the system log broke off": (
            VOLTAGE,
            seen["volts"] or bit(row, "throttled", NOW_LOW),
        ),
        "A guard had to reset my computer because it hung": (
            CRASH,
            bit(start, "power_reset", WATCHDOG),
        ),
        "The log breaks off without a goodbye before a cold start": (
            POWER,
            bit(start, "rsts", POWER_ON),
        ),
        "The system log breaks off and nothing tells the reason": (UNKNOWN, True),
    }
    return next((cause, proof) for proof, (cause, holds) in proofs.items() if holds)


CAUSES = {
    HEAT: "I was too hot and switched off",
    VOLTAGE: "I got too little voltage",
    POWER: "I lost my power: a power cut, a pulled plug or a button held for long",
    CRASH: "My system crashed",
    PLANNED: "Somebody switched me off or restarted me on purpose",
    NETWORK: "I never was off: the network did not carry me",
    UNKNOWN: "The cause is unknown, and I do not guess",
}
NEXT = {
    HEAT: "Next step: give me air and clean my fan",
    VOLTAGE: "Next step: give me the official 27 W USB-C power supply of the Raspberry Pi 5",
    POWER: "Next step: look at my plug and at the fuse; if you held my button because I hung, run make diagnose-reboot",
    CRASH: "Next step: run make diagnose-reboot and keep what it prints",
    PLANNED: "Next step: nothing, but type the passphrase sooner after a restart",
    NETWORK: "Next step: restart the router when it happens again",
    UNKNOWN: "Next step: run make diagnose-reboot and look at my lamp the next time",
}


def feelings(row):
    """Args:
        row: last values before the silence.

    Returns:
        One sentence with them.
    """
    degrees, fan, bits = row["temperature"], row["fan"], row["throttled"]
    parts = ["no temperature" if degrees is None else f"{degrees} degrees"]
    parts.append("no fan" if fan is None else f"a fan at {fan} turns")
    if bits is None:
        parts.append("no word about the voltage")
    else:
        parts.append("too little voltage" if bits & NOW_LOW else "enough voltage")
    if row["net"] in LOST:
        parts.append("no network")
    return f"Just before that I had {', '.join(parts)}"


def explain(store, minutes, here):
    """Args:
        store: the open value file.
        minutes: shorter silences do not count.
        here: the present moment with at, boot and up.

    Returns:
        The cause and five sentences, or None and one sentence without any silence.
    """
    found = silences(store.rows(), minutes, here)
    if not found:
        return None, ["I was not silent in the last seven days"]
    silence = last_silence(found)
    before = silence["row"]["boot"]
    start = store.boot(silence["after"]) if fell(silence) else None
    if start is None and silence["after"] == here["boot"]:
        start = here
    lines = journal(before) if fell(silence) else []
    cause, proof = judge(silence, store.goodbye(before), lines, start)
    start, end = (
        time.strftime("%d.%m. %H:%M", time.localtime(silence[edge]))
        for edge in ("start", "end")
    )
    long = round((silence["end"] - silence["start"]) / 60)
    return cause, [
        f"I was silent from {start} to {end}, that is {long} minutes",
        CAUSES[cause],
        proof,
        feelings(silence["row"]),
        NEXT[cause],
    ]
