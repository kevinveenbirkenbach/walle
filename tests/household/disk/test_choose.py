import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from homedisk import adopt, attached, choose, hardware, host
from homedisk.host import RefusedError

from ._disks import device, system_disk


def incus(pools=(), boxes=()):
    """
    Args:
        pools: storage pools as Incus lists them.
        boxes: instances as Incus lists them.

    Returns:
        A stand-in for run that answers the two list commands, and pvs with
        one volume group.
    """

    def run(command):
        if command[0] == "pvs":
            return "  group\n"
        return json.dumps(list(pools if command[1] == "storage" else boxes))

    return unittest.mock.patch.object(choose, "run", run)


class ChooseTest(unittest.TestCase):
    def setUp(self):
        self.free = device("sda", serial="FREE")
        self.disks = [system_disk(), self.free]
        self.claimed = set()
        self.enterContext(unittest.mock.patch.object(attached, "disks", lambda: self.disks))
        self.enterContext(
            unittest.mock.patch.object(attached, "is_claimed", lambda path: path in self.claimed)
        )

    def assert_refused(self, serial, naming, **answers):
        with incus(**answers), self.assertRaises(RefusedError) as caught:
            choose.choose(serial)
        self.assertIn(naming, str(caught.exception))
        return str(caught.exception)

    def test_each_refusal_says_why_in_one_sentence(self):
        mounted = device("sda", serial="FREE", children=[device("sda1", type="part", mountpoints=["/mnt/old"])])
        opened = device("sda", serial="FREE", children=[device("opened", type="crypt")])
        pool = [{"name": "big", "config": {"source": "/dev/sda"}}]
        for serial, disks, pools, why in (
            ("SYS", [system_disk()], [], "system disk"),
            ("FREE", [mounted], [], "mounted"),
            ("FREE", [self.free], pool, "Incus"),
            ("FREE", [opened], [], "is open"),
            ("", [self.free], [], "SERIAL is missing"),
            ("WRONG", [self.free], [], "no disk has the serial"),
            ("FREE", [self.free, device("sdb", serial="FREE")], [], "same serial"),
        ):
            self.disks = disks
            with self.subTest(why=why):
                said = self.assert_refused(serial, why, pools=pools)
                self.assertNotRegex(said, r"\n|[.!?] ")

    def test_a_free_disk_is_chosen(self):
        with incus():
            self.assertEqual(choose.choose("FREE"), self.free)

    def test_a_missing_or_unknown_serial_is_refused(self):
        self.assert_refused("", "SERIAL")
        self.assert_refused("free", "FREE")
        self.assert_refused("FRE", "FREE")

    def test_a_serial_two_disks_report_is_refused(self):
        self.disks.append(device("sdb", serial="FREE"))
        self.assert_refused("FREE", "/dev/sdb")

    def test_disks_without_a_serial_are_never_chosen(self):
        self.disks = [device("sda"), device("sdb", serial=" ")]
        self.assert_refused("", "SERIAL")
        self.assert_refused(" ", " ")

    def test_the_system_disk_is_refused(self):
        self.assert_refused("SYS", "/dev/vda")

    def test_a_disk_with_only_boot_files_or_swap_counts_as_system(self):
        for place in ("/boot/firmware", "[SWAP]"):
            part = device("sdc1", type="part", mountpoints=[place])
            self.disks = [device("sdc", serial="CARD", children=[part])]
            with self.subTest(place=place):
                self.assertTrue(attached.is_system(self.disks[0]))
                self.assert_refused("CARD", "/dev/sdc")

    def test_a_mounted_partition_is_refused_and_its_place_named(self):
        part = device("sda1", type="part", mountpoints=["/mnt/old"])
        self.free["children"] = [part]
        self.assert_refused("FREE", "/mnt/old")

    def test_an_open_mapping_is_refused(self):
        self.free["children"] = [device("opened", type="crypt")]
        self.assert_refused("FREE", "/dev/opened")

    def test_a_disk_the_kernel_claims_elsewhere_is_refused(self):
        self.free["children"] = [device("sda1", type="part")]
        self.claimed.add("/dev/sda1")
        self.assert_refused("FREE", "/dev/sda1")

    def test_a_disk_incus_names_by_path_uuid_or_box_is_refused(self):
        self.free["children"] = [device("sda1", type="part", uuid="1234-abcd")]
        raw = {"type": "unix-block", "source": "/dev/sda1", "path": "/dev/xvda"}
        cases = (
            {"pools": [{"name": "big", "config": {"source": "/dev/sda"}}]},
            {"pools": [{"name": "big", "config": {"source": "1234-abcd"}}]},
            {"boxes": [{"name": "big", "expanded_devices": {"raw": raw}}]},
        )
        for answers in cases:
            with self.subTest(answers=answers):
                self.assert_refused("FREE", "big", **answers)

    def test_a_pool_incus_names_by_its_lvm_group_is_refused(self):
        self.free["children"] = [device("sda1", type="part", fstype="LVM2_member")]
        for key in ("source", "lvm.vg_name"):
            pools = [{"name": "big", "config": {key: "group"}}]
            with self.subTest(key=key):
                self.assert_refused("FREE", "big", pools=pools)

    def test_lvm_that_nothing_here_can_read_is_refused(self):
        self.free["children"] = [device("sda1", type="part", fstype="LVM2_member")]

        def run(command):
            return host.run(command) if command[0] == "pvs" else "[]"

        with (
            unittest.mock.patch.object(choose, "run", run),
            unittest.mock.patch.dict(os.environ, {"PATH": "/nowhere"}),
            self.assertRaises(RefusedError) as caught,
        ):
            choose.choose("FREE")
        self.assertIn("pvs", str(caught.exception))

    def test_a_dataset_in_a_zfs_pool_counts_as_the_pool(self):
        self.free["children"] = [device("sda1", type="part", label="tank")]
        for name in ("tank", "tank/incus"):
            pools = [{"name": "big", "config": {"source": name}}]
            with self.subTest(name=name):
                self.assert_refused("FREE", "big", pools=pools)

    def test_a_disk_a_box_gets_by_its_numbers_is_refused(self):
        part = device("sda1", type="part", **{"maj:min": "8:1"})
        self.free.update({"maj:min": "8:0", "children": [part]})
        for minor, given in (("0", True), ("1", True), ("16", False)):
            numbers = {"type": "unix-block", "major": "8", "minor": minor}
            devices = {"data": {**numbers, "path": "/dev/data"}}
            boxes = [{"name": "big", "expanded_devices": devices}]
            with self.subTest(minor=minor):
                if given:
                    self.assert_refused("FREE", "big", boxes=boxes)
                else:
                    with incus(boxes=boxes):
                        self.assertEqual(choose.choose("FREE"), self.free)

    def test_a_volume_in_an_lvm_group_counts_as_the_group(self):
        self.free["children"] = [device("sda1", type="part", fstype="LVM2_member")]
        for source, given in (
            ("/dev/group/films", True),
            ("/dev/mapper/group-old--films", True),
            ("/dev/mapper/my--group-films", False),
            ("/dev/sdx", False),
        ):
            raw = {"type": "unix-block", "source": source, "path": "/dev/data"}
            boxes = [{"name": "big", "expanded_devices": {"raw": raw}}]
            with self.subTest(source=source), incus(boxes=boxes):
                if given:
                    self.assertRaises(RefusedError, choose.choose, "FREE")
                else:
                    self.assertEqual(choose.choose("FREE"), self.free)

    def test_a_link_to_the_disk_and_a_box_in_another_project_count(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "by-id").symlink_to("/dev/sda")
        raw = {"type": "unix-block", "source": str(folder / "by-id")}
        boxes = [{"name": "big", "expanded_devices": {"raw": raw}}]

        def run(command):
            return json.dumps(boxes if "--all-projects" in command else [])

        with unittest.mock.patch.object(choose, "run", run):
            self.assertRaises(RefusedError, choose.choose, "FREE")

    def test_the_other_devices_of_an_nvme_disk_lead_to_it_too(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        control = folder / "nvme0"
        for place, numbers in ((control, "237:0"), (control / "ng0n1", "236:0")):
            place.mkdir()
            (place / "dev").write_text(f"{numbers}\n")
        (folder / "block" / "nvme0n1").mkdir(parents=True)
        (folder / "block" / "nvme0n1" / "device").symlink_to(control)
        self.assertEqual(
            hardware.side_doors("nvme0n1", folder / "block"),
            {"/dev/nvme0", "237:0", "/dev/ng0n1", "236:0"},
        )

    def test_the_scsi_device_and_the_usb_case_of_a_disk_lead_to_it_too(self):
        case = Path(self.enterContext(tempfile.TemporaryDirectory()), "usb1", "1-1")
        inner = case / "1-1:1.0" / "0:0:0:0"
        (inner / "scsi_generic" / "sg3").mkdir(parents=True)
        (inner / "scsi_generic" / "sg3" / "dev").write_text("21:3\n")
        for name, text in (("idVendor", "174c"), ("idProduct", "1352")):
            (case / name).write_text(f"{text}\n")
        block = case.parents[1] / "block"
        (block / "sda").mkdir(parents=True)
        (block / "sda" / "device").symlink_to(inner)
        self.enterContext(unittest.mock.patch.object(attached, "BLOCK", block))
        self.assertEqual(hardware.usb_of("sda", block)["vendorid"], "174c")
        for rule, given in (
            ({"type": "unix-char", "source": "/dev/sg3"}, True),
            ({"type": "unix-char", "major": "21", "minor": "3", "path": "/x"}, True),
            ({"type": "usb", "vendorid": "174C", "productid": "1352"}, True),
            ({"type": "usb"}, True),
            ({"type": "usb", "vendorid": "046d"}, False),
            ({"type": "unix-hotplug", "vendorid": "174c"}, True),
            ({"type": "unix-hotplug", "subsystem": "tty"}, False),
            ({"type": "nic", "source": "/dev/sda"}, False),
        ):
            names = choose.names_of(self.free)
            with self.subTest(rule=rule):
                self.assertEqual(
                    choose.is_given(rule, names, hardware.usb_of("sda", block)), given
                )

    def test_a_copy_of_the_disk_next_to_it_is_refused(self):
        self.free["uuid"] = "1234"
        adopt.refuse_twin(self.free)
        self.disks.append(device("sdb", serial="COPY", uuid="1234"))
        with self.assertRaises(RefusedError) as caught:
            adopt.refuse_twin(self.free)
        self.assertIn("/dev/sdb", str(caught.exception))

    def test_pools_and_boxes_on_other_disks_do_not_matter(self):
        pools = [{"name": "p", "config": {"source": "/var/lib/incus/disks/p.img"}}]
        root = {"type": "disk", "path": "/", "pool": "p"}
        boxes = [{"name": "b", "expanded_devices": {"root": root}}]
        with incus(pools, boxes):
            self.assertEqual(choose.choose("FREE"), self.free)


if __name__ == "__main__":
    unittest.main()
