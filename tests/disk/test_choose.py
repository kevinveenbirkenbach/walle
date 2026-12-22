import json
import unittest
from unittest import mock

from homedisk import adopt, attached, choose
from homedisk.host import RefusedError

from .disks import device, system_disk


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

    return mock.patch.object(choose, "run", run)


class ChooseTest(unittest.TestCase):
    def setUp(self):
        self.free = device("sda", serial="FREE")
        self.disks = [system_disk(), self.free]
        self.claimed = set()
        self.enterContext(mock.patch.object(attached, "disks", lambda: self.disks))
        self.enterContext(
            mock.patch.object(attached, "is_claimed", lambda path: path in self.claimed)
        )

    def assert_refused(self, serial, naming, **answers):
        with incus(**answers), self.assertRaises(RefusedError) as caught:
            choose.choose(serial)
        self.assertIn(naming, str(caught.exception))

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
        pools = [{"name": "big", "config": {"source": "group"}}]
        with mock.patch.object(choose.shutil, "which", return_value="/sbin/pvs"):
            self.assert_refused("FREE", "big", pools=pools)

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
