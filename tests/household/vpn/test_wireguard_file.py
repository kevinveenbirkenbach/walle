import io
import os
import stat
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "household" / "vpn"))

from wireguard_file import Refusal, parse, read_closed

from tests.household.vpn import _samples as samples


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.private, self.public, self.preshared = (samples.key() for _ in range(3))
        self.air = samples.airvpn(self.private, self.public, self.preshared)

    def refused(self, text):
        with self.assertRaises(Refusal) as caught:
            parse(text)
        for secret in (self.private, self.preshared):
            self.assertNotIn(secret, str(caught.exception))

    def test_airvpn_keeps_ipv4_and_both_keys(self):
        profile = parse(self.air)
        self.assertEqual(profile.address, "10.139.7.21/32")
        self.assertEqual(profile.dns, ["10.128.0.1"])
        self.assertEqual((profile.host, profile.port), (samples.SERVER, 1637))
        self.assertEqual(profile.public_key, self.public)
        self.assertEqual(profile.private_key, self.private)
        self.assertEqual(profile.preshared_key, self.preshared)

    def test_mullvad_has_no_preshared_key(self):
        profile = parse(samples.mullvad(self.private, self.public))
        self.assertEqual(profile.address, "10.66.12.34/32")
        self.assertEqual(profile.dns, ["10.64.0.1"])
        self.assertEqual((profile.host, profile.port), ("198.51.100.7", 51820))
        self.assertEqual(profile.preshared_key, "")

    def test_proton_with_windows_line_ends(self):
        profile = parse(samples.proton(self.private, self.public))
        self.assertEqual(profile.address, "10.2.0.2/32")
        self.assertEqual(profile.dns, ["10.2.0.1"])
        self.assertEqual((profile.host, profile.port), ("203.0.113.9", 51820))

    def test_hook_lines_never_reach_the_profile(self):
        text = self.air.replace("MTU = 1320", "PostUp = touch /tmp/owned")
        self.assertNotIn("owned", repr(parse(text)))

    def test_repr_hides_the_keys(self):
        shown = repr(parse(self.air))
        self.assertNotIn(self.private, shown)
        self.assertNotIn(self.preshared, shown)

    def test_no_private_key(self):
        self.refused(self.air.replace(f"PrivateKey = {self.private}\n", ""))
        self.refused(self.air.replace(self.private, ""))

    def test_damaged_keys(self):
        self.refused(self.air.replace(self.private, self.private[:-2]))
        self.refused(self.air.replace(self.preshared, self.preshared + "A"))
        self.refused(self.air.replace(self.public, "server"))

    def test_two_private_keys(self):
        line = f"PrivateKey = {self.private}\n"
        self.refused(self.air.replace(line, line + line))

    def test_two_servers_and_none(self):
        peer = self.air[self.air.index("[Peer]") :]
        self.refused(self.air + "\n" + peer)
        self.refused(self.air.replace(peer, ""))

    def test_no_ipv4_address(self):
        self.refused(self.air.replace("10.139.7.21/32,", ""))

    def test_two_ipv4_addresses(self):
        self.refused(self.air.replace("10.139.7.21/32,", "10.139.7.21/32,10.1.1.1/32,"))

    def test_only_a_part_of_the_internet(self):
        self.refused(self.air.replace("0.0.0.0/0", "10.0.0.0/8"))
        self.refused(self.air.replace("0.0.0.0/0", "0.0.0.0/1"))

    def test_two_halves_are_the_whole_internet(self):
        profile = parse(self.air.replace("0.0.0.0/0", "0.0.0.0/1,128.0.0.0/1"))
        self.assertEqual(profile.host, samples.SERVER)

    def test_no_ipv4_name_server(self):
        self.refused(self.air.replace("10.128.0.1, ", ""))

    def test_search_domain_beside_the_name_server(self):
        profile = parse(self.air.replace("DNS = ", "DNS = lan.example.org, "))
        self.assertEqual(profile.dns, ["10.128.0.1"])

    def test_unusable_endpoints(self):
        for endpoint in (
            "",
            samples.SERVER,
            f"{samples.SERVER}:0",
            f"{samples.SERVER}:65536",
            "[2001:db8::1]:1637",
            "1.2.3:1637",
            "$(id):1637",
            "-x:1637",
        ):
            with self.subTest(endpoint=endpoint):
                self.refused(self.air.replace(f"{samples.SERVER}:1637", endpoint))

    def test_files_of_another_kind(self):
        for text in (
            "",
            "client\nremote server.example.org 443\n",
            "<html><body>Sign in</body></html>",
            self.air.replace("[Interface]\n", ""),
            self.air + "[Service]\nExecStart = /bin/true\n",
        ):
            with self.subTest(text=text[:20]):
                self.refused(text)


class Watched(io.FileIO):
    modes: ClassVar[list] = []

    def read(self, size):
        self.modes.append(stat.S_IMODE(os.fstat(self.fileno()).st_mode))
        return super().read(size)


class ReadClosedTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tunnel.conf"

    def mode(self):
        return stat.S_IMODE(self.path.stat().st_mode)

    def test_file_open_to_others_is_closed(self):
        self.path.write_text("text", encoding="utf-8")
        self.path.chmod(0o644)
        self.assertEqual(read_closed(str(self.path)), ("text", True))
        self.assertEqual(self.mode(), 0o600)

    def test_file_is_closed_before_its_first_byte_is_read(self):
        self.path.write_text("text", encoding="utf-8")
        self.path.chmod(0o644)
        with unittest.mock.patch("wireguard_file.os.fdopen", Watched), unittest.mock.patch.object(Watched, "modes", []) as modes:
            self.assertEqual(read_closed(str(self.path)), ("text", True))
        self.assertEqual(set(modes), {0o600})

    def test_file_that_cannot_be_closed_is_not_read(self):
        self.path.write_text("text", encoding="utf-8")
        self.path.chmod(0o644)
        denied = unittest.mock.patch("wireguard_file.os.fchmod", side_effect=PermissionError)
        with denied, unittest.mock.patch("wireguard_file.os.fdopen", Watched), unittest.mock.patch.object(Watched, "modes", []) as modes:
            self.assertRaises(Refusal, read_closed, str(self.path))
        self.assertEqual(modes, [])

    def test_private_file_keeps_its_mode(self):
        self.path.write_text("text", encoding="utf-8")
        self.path.chmod(0o400)
        self.assertEqual(read_closed(str(self.path)), ("text", False))
        self.assertEqual(self.mode(), 0o400)

    def test_byte_order_mark_is_dropped(self):
        self.path.write_bytes(b"\xef\xbb\xbf[Interface]")
        self.assertEqual(read_closed(str(self.path))[0], "[Interface]")

    def test_missing_folder_pipe_binary_and_huge_are_refused(self):
        with self.assertRaises(Refusal):
            read_closed(str(self.path))
        with self.assertRaises(Refusal):
            read_closed(str(self.path.parent))
        os.mkfifo(self.path)
        with self.assertRaises(Refusal):
            read_closed(str(self.path))
        self.path.unlink()
        for content in (b"\xff\xfe\x00", b"#" * 70000):
            self.path.write_bytes(content)
            with self.assertRaises(Refusal):
                read_closed(str(self.path))


if __name__ == "__main__":
    unittest.main()
