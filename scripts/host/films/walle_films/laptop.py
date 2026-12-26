import re
import shutil
import statistics
import subprocess
import time
from pathlib import Path

LEAST_MEMORY = 30
MOST_HEAT, READINGS = 94, 5
LEAST_DISK = 20_000_000_000
MOST_GRAPHICS, LEAST_GRAPHICS_MEMORY = 30, 2000
GRAPHICS = ("nvidia-smi", "--query-gpu=utilization.gpu,memory.free", "--format=csv,noheader,nounits")


def memory(text):
    """Args:
        text: what /proc/meminfo says.

    Returns:
        How much of the memory is free, in percent.
    """
    size = {name: int(value) for name, value in re.findall(r"^(\w+): +(\d+) kB$", text, re.MULTILINE)}
    return 100 * size["MemAvailable"] // size["MemTotal"]


def heat(zones):
    """Args:
        zones: the folder with the heat sensors of the kernel.

    Returns:
        How hot the processor is, in degrees: the middle one of some readings, one per second.
    """
    kinds = zones.glob("thermal_zone*/type")
    packages = [each.parent for each in kinds if each.read_text(encoding="utf-8").strip() == "x86_pkg_temp"]
    readings = []
    for _ in range(READINGS):
        readings.append(max(int((each / "temp").read_text(encoding="utf-8")) // 1000 for each in packages))
        time.sleep(1)
    return statistics.median(readings)


def graphics(text):
    """Args:
        text: the answer to GRAPHICS.

    Returns:
        Why the graphics card is not free, or nothing.
    """
    used, free = map(int, text.splitlines()[0].split(","))
    if used > MOST_GRAPHICS or free < LEAST_GRAPHICS_MEMORY:
        return f"the graphics card is busy ({used} % used, {free} MB free)"
    return ""


def reason_to_wait(work):
    """Args:
        work: a folder on the disk that takes the pieces.

    Returns:
        Why nothing is rendered at this moment, or nothing.
    """
    free = memory(Path("/proc/meminfo").read_text(encoding="utf-8"))
    if free < LEAST_MEMORY:
        return f"only {free} % of the memory are free"
    disk = shutil.disk_usage(work).free
    if disk < LEAST_DISK:
        return f"only {disk // 10**9} GB of the disk are free"
    degrees = heat(Path("/sys/class/thermal"))
    if degrees > MOST_HEAT:
        return f"the processor is {degrees} degrees hot"
    answer = subprocess.run(GRAPHICS, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    return "the graphics card does not answer" if answer.returncode else graphics(answer.stdout)
