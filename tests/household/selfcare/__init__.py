import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PROGRAM = ROOT / "scripts" / "household" / "selfcare"

sys.path.insert(0, str(PROGRAM))
FIRST, SECOND = "a" * 32, "b" * 32
HEALTHY = "running\tUp 2 hours (healthy)"
ILL = "running\tUp 2 hours (unhealthy)"
ROUTER = "192.0.2.1"
ROUTES = (
    "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
    "eth0\t00000000\t010200C0\t0003\t0\t0\t100\t00000000\n"
)
FILES = {
    "proc/sys/kernel/random/boot_id": f"{FIRST}\n",
    "proc/meminfo": "MemTotal: 16000000 kB\nMemAvailable: 8000000 kB\n",
    "proc/net/route": ROUTES,
    "sys/devices/platform/cooling_fan/hwmon/hwmon3/fan1_input": "3000\n",
    "boot/firmware/cmdline.txt": "root=/dev/mapper/root rootwait\n",
    "sys/fs/cgroup/cgroup.controllers": "cpu io memory pids\n",
    "sys/fs/cgroup/lxc.payload.walle/memory.max": f"{3840 << 20}\n",
    "sys/fs/cgroup/lxc.payload.walle/memory.current": f"{900 << 20}\n",
    "sys/fs/cgroup/lxc.payload.walle/memory.stat": f"active_file {100 << 20}\ninactive_file 0\n",
    "throttled": "0x0\n",
    "btrfs": "[/dev/sda].write_io_errs    0\n",
    "containers/ollama": HEALTHY,
    "containers/homeassistant": HEALTHY,
    "after-restart": ILL,
    "models": "qwen:4b abc 3GB\nnomic-embed-text def 1GB\n",
    "backup": "",
    "backup-box": "",
    "jobs": "",
    "systemd": "systemd 257 (257.9-1~deb13u1)\n",
    "calls": "",
    "messages": "",
    "urls": "",
    "signs": "",
    "etc/token": "made-up\n",
    "etc/sign_key": "made-up\n",
}
