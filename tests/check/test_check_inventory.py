import contextlib
import copy
import io
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "check"))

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
        "hotplug": [{"id": "1d6b:b206", "reason": "camera"}],
        "wifi": {"enabled": False, "reason": "none"},
        "agent": {
            "allowlist": [
                {"path": "/dev/gpiochip0", "reason": "gpio"},
                {"path": "/dev/video0", "reason": "camera"},
            ],
            "hotplug": [{"class": "video4linux", "reason": "camera"}],
        },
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
                    "storage_pool": {"size": "20GiB"},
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
                                "hotplug": ["1d6b:b206"],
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
    "ROBOT_DEVICE_HOTPLUG": ["video4linux"],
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
        return self.check_files("pi", "instance")

    def check_files(self, *names):
        files = {
            "pi": self.write("pi.yml", self.pi, self.pi_extra),
            "instance": self.write("instance.yml", self.instance, self.instance_extra),
        }
        argv = ["--access", self.write("access.yml", self.access), "--instance-host", HOST]
        for name in names:
            argv += [f"--{name}", files[name]]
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

    def test_a_file_that_is_not_named_holds_nothing_up(self):
        instance_of(self.pi)["devices"]["unix_char"].append("/dev/mem")
        self.assertEqual(self.check_files("pi")[0], 1)
        self.assertEqual(self.check_files("instance")[0], 0)

    def test_without_any_file_nothing_is_called_fine(self):
        with self.assertRaises(SystemExit) as stopped:
            self.check_files()
        self.assertNotEqual(stopped.exception.code, 0)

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

    def test_a_pool_that_cannot_hold_the_box_blocks(self):
        pool = self.pi["applications"]["svc-virt-incus"]["services"]["incus"]["storage_pool"]
        for size, code in (("16GiB", 0), ("15GiB", 1), ("plenty", 1), (None, 0)):
            with self.subTest(size):
                pool["size"] = size
                found, out, _ = self.run_check()
                self.assertEqual(found, code, out)
                self.assertEqual("storage_pool.size" in out, size != "16GiB")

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

    def test_tunnel_switch_that_core_does_not_take_blocks(self):
        for value in ("true", "false", 1, check_inventory.PLACEHOLDER):
            with self.subTest(value=value):
                code, out, _ = self.tunnel(enabled=value)
                self.assertEqual(code, 1)
                self.assertIn("provider.enabled", out)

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

    def home(self, **changes):
        limits = {"cpu": 2, "memory": "2GiB", "disk": "16GiB"}
        door = {"listen": "tcp:0.0.0.0:8443", "connect": "tcp:127.0.0.1:443"}
        self.access["home"] = {
            "box": {"type": "container", "limits": limits},
            "network": {"proxies": [door | {"reason": "web"}]},
        }
        incus = self.pi["applications"]["svc-virt-incus"]["services"]["incus"]
        incus["instances"]["third"] = {"type": "container"}
        incus["instances"]["home"] = {
            "type": "container",
            "limits": limits,
            "devices": {"hotplug": ["10c4:ea60"], "proxy": [door]},
        } | changes

    def check_home(self, **changes):
        self.home(**changes)
        ways = [{"cidr": "192.0.2.9/32", "proto": "tcp", "port": 80}]
        files = {
            "--access": self.write("access.yml", self.access),
            "--pi": self.write("pi.yml", self.pi, self.pi_extra),
            "--instance": self.write("instance.yml", self.instance, self.instance_extra),
            "--home-lan": self.write("lan.yml", ways),
        }
        argv = [word for pair in files.items() for word in pair]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_inventory.main([*argv, "--instance-host", HOST, "--home-host", "home"])
        return code, out.getvalue()

    def test_the_second_box_is_checked_too(self):
        open_port = {"listen": "tcp:0.0.0.0:8123", "connect": "tcp:127.0.0.1:8123"}
        lan = {"cidr": "192.0.2.0/24", "proto": "tcp", "port": 80}
        for changes, word in (
            ({}, None),
            ({"lan_egress": [lan | {"cidr": "192.0.2.9/32"}]}, None),
            ({"lan_egress": [lan]}, "lan_egress"),
            ({"lan_egress": [lan | {"cidr": "192.0.2.8/32"}]}, "lan_egress"),
            ({"lan_egress": [{"cidr": "192.0.2.9/32"}]}, "lan_egress"),
            ({"devices": {"proxy": [open_port]}}, "8123"),
            ({"devices": {"usb": ["10c4:ea60"]}}, "usb"),
            ({"limits": {"cpu": 2, "memory": "6GiB", "disk": "16GiB"}}, "memory"),
        ):
            with self.subTest(changes):
                code, out = self.check_home(**changes)
                self.assertEqual(code, 0 if word is None else 1)
                self.assertNotIn("192.0.2.9", out)
                if word is not None:
                    self.assertRegex(out, f"BLOCK: .*instances.home.*{word}")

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

    def test_a_hotplug_class_beyond_access_blocks(self):
        self.instance["ROBOT_DEVICE_HOTPLUG"].append("sound")
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("ROBOT_DEVICE_HOTPLUG", out)

    def test_a_hotplug_usb_id_beyond_access_blocks(self):
        instance_of(self.pi)["devices"]["hotplug"].append("05e3:0011")
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("devices.hotplug", out)

    def test_a_wifi_adapter_passes_only_when_allowed_and_is_never_named(self):
        adapter = "wlx00c0ca123456"
        instance_of(self.pi)["devices"]["wifi"] = adapter
        for allowed, status in ((False, 1), (True, 0)):
            with self.subTest(allowed=allowed):
                self.access["devices"]["wifi"]["enabled"] = allowed
                code, out, err = self.run_check()
                self.assertEqual(code, status)
                self.assertEqual("devices.wifi" in out, not allowed)
                self.assertNotIn(adapter, out + err)

    def test_an_allowed_wifi_adapter_may_be_missing(self):
        self.access["devices"]["wifi"]["enabled"] = True
        code, out, _ = self.run_check()
        self.assertEqual(code, 0)
        self.assertIn("devices.wifi", out)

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

    def share(self, in_access, **granted):
        shared = {"source": "/srv/disk/shared", "path": "/srv/shared"}
        rule = {"readonly": in_access, "reason": "films"}
        self.access["storage"]["shared_directory"] = {**shared, **rule}
        instance_of(self.pi)["shared_directory"] = {**shared, **granted}

    def test_shared_directory_without_access_blocks(self):
        self.share(True, readonly=True)
        self.access["storage"]["shared_directory"] = None
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("shared_directory", out)

    def test_shared_directory_as_in_access_passes(self):
        for readonly in (True, False):
            with self.subTest(readonly=readonly):
                self.share(readonly, readonly=readonly)
                code, out, _ = self.run_check()
                self.assertEqual(code, 0)
                self.assertNotIn("shared_directory", out)

    def test_shared_directory_one_folder_higher_blocks(self):
        self.share(True, readonly=True, source="/srv/disk")
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("shared_directory.source", out)

    def test_shared_directory_with_a_key_nobody_allowed_blocks(self):
        self.share(True, readonly=True, propagation="rshared")
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("shared_directory.propagation", out)

    def test_shared_directory_writable_or_silent_blocks(self):
        for granted in ({}, {"readonly": False}, {"readonly": "no"}):
            with self.subTest(granted=granted):
                self.share(True, **granted)
                code, out, _ = self.run_check()
                self.assertEqual(code, 1)
                self.assertIn("shared_directory", out)

    def test_a_box_without_a_home_disk_passes(self):
        self.share(True)
        instance_of(self.pi)["shared_directory"] = None
        code, out, _ = self.run_check()
        self.assertEqual(code, 0)
        self.assertNotIn("shared_directory", out)


if __name__ == "__main__":
    unittest.main()
