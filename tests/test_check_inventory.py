import contextlib
import copy
import io
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "check"))

import check_inventory

HOST = "box"
SECRET = "S3cretVaultPayload0815"
VAULT_BLOCK = f"""
admin_password: !vault |
  $ANSIBLE_VAULT;1.1;AES256
  {SECRET}
"""

ACCESS = {
    "box": {
        "type": "container",
        "image": "images:debian/13",
        "limits": {"cpu": 2, "memory": "4GiB", "disk": "16GiB"},
        "autostart": True,
        "nesting": {"enabled": True, "reason": "docker"},
        "snapshot_certificate": {"enabled": False, "reason": "later"},
    },
    "devices": {
        "gid": {"value": 44, "reason": "video"},
        "gpu": {"enabled": False, "reason": "none"},
        "unix_char": [
            {"path": "/dev/gpiochip0", "reason": "gpio"},
            {"path": "/dev/video0", "reason": "camera"},
        ],
        "usb": [{"id": "1d6b:b206", "reason": "camera"}],
    },
    "network": {
        "proxies": [
            {
                "listen": "tcp:0.0.0.0:80",
                "connect": "tcp:127.0.0.1:80",
                "reason": "web",
            },
        ],
        "lan_egress": [],
    },
    "storage": {"volumes": []},
    "rights": {
        "terminal_mode": {"value": "user", "reason": "own box"},
        "terminal_snapshot_required": {"value": True, "reason": "restore point"},
    },
}

PI = {
    "applications": {
        "svc-virt-incus": {
            "services": {
                "incus": {
                    "instances": {
                        HOST: {
                            "type": "container",
                            "image": "images:debian/13",
                            "limits": {"cpu": 2, "memory": "4GiB", "disk": "16GiB"},
                            "ipv4": "192.0.2.20",
                            "devices": {
                                "gid": 44,
                                "gpu": False,
                                "unix_char": ["/dev/gpiochip0", "/dev/video0"],
                                "usb": ["1d6b:b206"],
                                "proxy": [
                                    {
                                        "listen": "tcp:0.0.0.0:80",
                                        "connect": "tcp:127.0.0.1:80",
                                    }
                                ],
                            },
                            "shared_directory": None,
                            "autostart": True,
                            "nesting": True,
                            "lan_egress": [],
                            "snapshot_certificate": False,
                        }
                    }
                }
            }
        }
    }
}

INSTANCE = {
    "ROBOT_DEVICE_ALLOWLIST": ["/dev/gpiochip0", "/dev/video0"],
    "applications": {
        "web-app-hermes": {
            "services": {
                "hermes": {
                    "terminal": {
                        "mode": "user",
                        "snapshot": {
                            "required": True,
                            "api": "",
                            "server_certificate": "",
                        },
                    }
                }
            }
        }
    },
}


def instance_of(pi):
    return pi["applications"]["svc-virt-incus"]["services"]["incus"]["instances"][HOST]


class CheckInventoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pi = copy.deepcopy(PI)
        self.instance = copy.deepcopy(INSTANCE)
        self.access = copy.deepcopy(ACCESS)
        self.pi_extra = VAULT_BLOCK
        self.instance_extra = VAULT_BLOCK

    def write(self, name, data, extra=""):
        path = Path(self.tmp.name) / name
        path.write_text(yaml.safe_dump(data, sort_keys=False) + extra, encoding="utf-8")
        return str(path)

    def run_check(self):
        argv = [
            "--access",
            self.write("access.yml", self.access),
            "--pi",
            self.write("pi.yml", self.pi, self.pi_extra),
            "--instance",
            self.write("instance.yml", self.instance, self.instance_extra),
            "--instance-host",
            HOST,
        ]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_inventory.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_clean(self):
        code, out, _ = self.run_check()
        self.assertEqual(code, 0)
        self.assertEqual(
            [line.split(" ", 1)[0] for line in out.splitlines()], ["OK:", "OK:"]
        )

    def test_extra_device_blocks(self):
        instance_of(self.pi)["devices"]["unix_char"].append("/dev/mem")
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("BLOCK:", out)
        self.assertIn("/dev/mem", out)

    def test_wifi_adapter_follows_access(self):
        instance_of(self.pi)["devices"]["wifi"] = "wlan1"
        self.assertEqual(self.run_check()[0], 1)
        self.access["devices"]["wifi"] = {"value": "wlan1", "reason": "robot"}
        code, out, _ = self.run_check()
        self.assertEqual((code, out.count("WARN:")), (0, 0))
        instance_of(self.pi)["devices"]["wifi"] = "wlan0"
        self.assertEqual(self.run_check()[0], 1)
        del instance_of(self.pi)["devices"]["wifi"]
        code, out, _ = self.run_check()
        self.assertEqual((code, out.count("WARN:")), (0, 1))

    def test_higher_limit_blocks(self):
        instance_of(self.pi)["limits"]["memory"] = "8GiB"
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("limits.memory", out)

    def test_second_instance_on_box_ipv4_blocks(self):
        incus = self.pi["applications"]["svc-virt-incus"]["services"]["incus"]
        incus["instances"]["shadow"] = {
            "ipv4": instance_of(self.pi)["ipv4"],
            "lan_egress": [{"to": "192.0.2.0/24"}],
        }
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("instances.shadow shares the box ipv4", out)

    def test_quoted_true_flag_blocks(self):
        instance_of(self.pi)["snapshot_certificate"] = "true"
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("snapshot_certificate is true", out)

    def test_quoted_false_flag_passes(self):
        instance_of(self.pi)["snapshot_certificate"] = "False"
        code, out, _ = self.run_check()
        self.assertEqual(code, 0)
        self.assertNotIn("BLOCK:", out)

    def test_vaulted_flag_blocks(self):
        instance_of(self.pi)["snapshot_certificate"] = check_inventory.PLACEHOLDER
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("no true or false value", out)

    def test_quoted_access_flag_fails(self):
        self.access["box"]["snapshot_certificate"]["enabled"] = "false"
        instance_of(self.pi)["snapshot_certificate"] = True
        code, _, err = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("box.snapshot_certificate.enabled must be true or false", err)

    def test_padded_snapshot_required_blocks(self):
        self.instance["applications"]["web-app-hermes"]["services"]["hermes"][
            "terminal"
        ]["snapshot"]["required"] = " true"
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("snapshot.required is not true for the role", out)

    def test_higher_terminal_mode_blocks(self):
        self.instance["applications"]["web-app-hermes"]["services"]["hermes"][
            "terminal"
        ]["mode"] = "root"
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("terminal.mode ranks above", out)

    def test_missing_allowlist_device_warns(self):
        self.instance["ROBOT_DEVICE_ALLOWLIST"].remove("/dev/video0")
        code, out, _ = self.run_check()
        self.assertEqual(code, 0)
        self.assertIn("WARN:", out)
        self.assertNotIn("BLOCK:", out)

    def test_vault_value_never_printed(self):
        vaulted_allowlist = f"""
ROBOT_DEVICE_ALLOWLIST:
  - /dev/gpiochip0
  - /dev/video0
  - !vault |
    $ANSIBLE_VAULT;1.1;AES256
    {SECRET}
"""
        del self.instance["ROBOT_DEVICE_ALLOWLIST"]
        self.instance_extra = VAULT_BLOCK + vaulted_allowlist
        code, out, err = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn(check_inventory.PLACEHOLDER, out)
        self.assertNotIn(SECRET, out + err)
        self.assertNotIn("ANSIBLE_VAULT", out + err)


if __name__ == "__main__":
    unittest.main()
