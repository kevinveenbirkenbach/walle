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

    def tunnel(self, **changes):
        provider = {
            "enabled": True,
            "scope": {"bridges": [{"name": "br0", "subnet": "192.0.2.16/28"}]},
        }
        roles = self.pi["applications"]
        roles["svc-net-wireguard"] = {"networks": {"provider": {**provider, **changes}}}
        return self.run_check()

    def test_tunnel_that_matches_access_passes(self):
        rule = {"cidr": "192.0.2.30/32", "proto": "tcp", "port": 8096}
        self.access["network"]["lan_egress"] = [{**rule, "reason": "films"}]
        instance_of(self.pi)["lan_egress"] = [rule]
        device = {"address": "192.0.2.30", "protocol": "tcp", "port": 8096}
        code, output, _ = self.tunnel(lan_egress=[device])
        self.assertEqual(code, 0, output)
        self.assertNotIn("WARN", output)

    def test_tunnel_that_opens_more_blocks_only_while_it_is_on(self):
        device = {"address": "192.0.2.30", "protocol": "tcp", "port": 8096}
        for change in (
            {"lan_egress": [device]},
            {"forwards": [{"port": 1}]},
            {"lan_ports": [{"port": 1, "protocol": "tcp"}]},
            {"mesh": [{"name": "home"}]},
            {"scope": {}},
            {"scope": {"bridges": [{"name": "br0", "subnet": "198.51.100.0/24"}]}},
        ):
            with self.subTest(change=change):
                self.assertEqual(self.tunnel(**change)[0], 1)
                self.assertEqual(self.tunnel(enabled=False, **change)[0], 0)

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
