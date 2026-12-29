import dataclasses
import errno
import http.server
import json
import os
import secrets
import socket
import socketserver
import ssl
import struct
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock as mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "household" / "vpn"))

import in_box
import on_pi

LOCAL = "127.0.0.1"


class NameServer(socketserver.BaseRequestHandler):
    code = 0
    twist = 0
    asked = []

    def answer(self, packet):
        self.asked.append(packet)
        own = bytes([packet[0] ^ self.twist])
        return own + packet[1:3] + bytes([self.code]) + packet[4:]

    def handle(self):
        packet, line = self.request
        line.sendto(self.answer(packet), self.client_address)


class TcpNameServer(NameServer):
    def handle(self):
        packet = self.request.recv(512)
        self.request.sendall(packet[:2])
        time.sleep(0.05)
        self.request.sendall(self.answer(packet[2:]))


class Gateway(http.server.BaseHTTPRequestHandler):
    platforms = {}

    def do_GET(self):
        known = self.headers["Authorization"] == "Bearer key"
        self.send_response(200 if known else 401)
        self.end_headers()
        self.wfile.write(json.dumps({"platforms": self.platforms}).encode())

    def log_message(self, *_args):
        pass


class InBoxTest(unittest.TestCase):
    def serve(self, server):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def closed_port(self):
        with socket.socket() as line:
            line.bind((LOCAL, 0))
            return line.getsockname()[1]

    def escape(self, probe):
        with (
            mock.patch.object(in_box, "ways_out", lambda *_args: {"a ping": [probe]}),
            mock.patch.object(in_box, "PROBE_LIMIT", 0.5),
        ):
            said = in_box.escape("ab", LOCAL)
        return {key: said[key] for key in ("out", "broken")}

    def web(self, text, status):
        class Echo(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status)
                self.end_headers()
                self.wfile.write(text.encode())

            def log_message(self, *_args):
                pass

        port = self.serve(http.server.HTTPServer((LOCAL, 0), Echo))
        plain = mock.Mock(wrap_socket=lambda line, server_hostname: line)
        real = socket.create_connection

        def connect(target, timeout):
            if target[0] == in_box.PUBLIC_V6:
                raise OSError(errno.ENETUNREACH, "")
            return real((LOCAL, port), timeout=timeout)

        return (
            mock.patch.object(ssl, "create_default_context", lambda: plain),
            mock.patch.object(socket, "create_connection", connect),
        )

    def raising(self, error):
        def probe():
            raise error

        return probe

    def test_every_way_the_pi_knows_is_tried_and_no_other(self):
        self.assertEqual(set(in_box.ways_out("ab", LOCAL)), set(on_pi.WAYS_OUT))

    def test_address_is_what_the_echo_service_says(self):
        for text, status, wanted in (
            ("198.51.100.9\n", 200, "198.51.100.9"),
            ("198.51.100.9", 500, ""),
            ("<html>", 200, ""),
        ):
            secure, connect = self.web(text, status)
            with self.subTest(text=text, status=status), secure, connect:
                said = in_box.address("192.0.2.9")
                self.assertEqual(said["address"], wanted)
                self.assertIs(said["ipv6"], False)

    def test_pi_learns_its_own_address_and_who_told_it(self):
        secure, connect = self.web("198.51.100.9", 200)
        servers = mock.patch.object(in_box, "echo_servers", lambda: ["192.0.2.9"])
        with secure, connect, servers:
            wanted = {"address": "198.51.100.9", "servers": ["192.0.2.9"]}
            self.assertEqual(in_box.address(), wanted)

    def test_address_tells_when_ipv6_gets_out(self):
        for error, wanted in ((None, True), (ConnectionRefusedError(), True)):
            with (
                self.subTest(error=error),
                mock.patch.object(in_box, "seen_address", lambda _servers: ""),
                mock.patch.object(socket, "create_connection", side_effect=error),
            ):
                self.assertIs(in_box.address("192.0.2.9")["ipv6"], wanted)

    def test_escape_tells_out_silent_and_broken_apart(self):
        denied = OSError(errno.EPERM, "")
        silent = OSError(errno.ENETUNREACH, "")
        scopeless = OSError(errno.EINVAL, "")
        for probe, out, broken in (
            (lambda: True, ["a ping"], []),
            (lambda: False, [], []),
            (self.raising(TimeoutError()), [], []),
            (self.raising(silent), [], []),
            (self.raising(scopeless), [], []),
            (self.raising(denied), [], ["a ping"]),
            (lambda: time.sleep(5), [], []),
        ):
            with self.subTest(out=out, broken=broken):
                self.assertEqual(self.escape(probe), {"out": out, "broken": broken})

    def test_connection_counts_even_when_it_is_refused(self):
        self.assertTrue(in_box.connects(LOCAL, self.closed_port()))
        with socket.create_server((LOCAL, 0)) as line:
            self.assertTrue(in_box.connects(LOCAL, line.getsockname()[1]))

    def test_lookup_needs_an_answer_from_the_name_server(self):
        port = self.serve(socketserver.UDPServer((LOCAL, 0), NameServer))
        with (
            mock.patch.object(in_box, "DNS_PORT", port),
            mock.patch.object(in_box, "PROBE_WAIT", 1),
        ):
            for code, known in ((0, True), (3, True), (2, False), (5, False)):
                with (
                    self.subTest(code=code),
                    mock.patch.object(NameServer, "code", code),
                ):
                    found = in_box.lookup(LOCAL, "ab", socket.SOCK_DGRAM)
                    self.assertEqual(found, known)
        with (
            mock.patch.object(in_box, "DNS_PORT", self.closed_port()),
            self.assertRaises(OSError),
        ):
            in_box.lookup(LOCAL, "ab", socket.SOCK_STREAM)

    def test_answer_to_another_question_does_not_count(self):
        port = self.serve(socketserver.UDPServer((LOCAL, 0), NameServer))
        with (
            mock.patch.object(in_box, "DNS_PORT", port),
            mock.patch.object(NameServer, "twist", 1),
        ):
            self.assertFalse(in_box.lookup(LOCAL, "ab", socket.SOCK_DGRAM))

    def test_name_is_asked_for_over_udp_and_tcp(self):
        udp = socketserver.UDPServer((LOCAL, 0), NameServer)
        port = self.serve(udp)
        self.serve(socketserver.TCPServer((LOCAL, port), TcpNameServer))
        for kind in (socket.SOCK_DGRAM, socket.SOCK_STREAM):
            with (
                self.subTest(kind=kind.name),
                mock.patch.object(in_box, "DNS_PORT", port),
                mock.patch.object(NameServer, "asked", []) as asked,
            ):
                self.assertTrue(in_box.lookup(LOCAL, "abcd", kind))
                self.assertIn(b"\x04abcd\x07example\x03com\x00", asked[0])

    def test_one_name_server_that_answers_is_enough(self):
        port = self.serve(socketserver.UDPServer((LOCAL, 0), NameServer))
        for servers, known in (([LOCAL], True), ([], False)):
            with (
                self.subTest(servers=servers),
                mock.patch.object(in_box, "DNS_PORT", port),
                mock.patch.object(in_box, "PROBE_WAIT", 0.2),
                mock.patch.object(
                    in_box, "name_servers", mock.Mock(return_value=servers)
                ),
                mock.patch.object(in_box, "PUBLIC_V4", ["127.0.0.9"]),
            ):
                self.assertIs(in_box.look_up("ab")["answered"], known)
                self.assertIs(in_box.look_up("ab", *servers)["answered"], known)

    def chat(self, platforms, **settings):
        port = self.serve(http.server.HTTPServer((LOCAL, 0), Gateway))
        values = {"API_SERVER_PORT": str(port), "API_SERVER_KEY": "key", **settings}
        with (
            mock.patch.object(Gateway, "platforms", platforms),
            mock.patch.dict(os.environ, values, clear=True),
        ):
            return in_box.chat()

    def test_chat_needs_a_connected_app_and_a_server_that_answers(self):
        with socket.create_server((LOCAL, 0)) as line:
            alive = f"https://{LOCAL}:{line.getsockname()[1]}"
            dead = f"https://{LOCAL}:{self.closed_port()}"
            for platforms, server, good in (
                ({"matrix": {"state": "connected"}}, alive, True),
                ({"matrix": {"state": "connected"}}, dead, False),
                ({"matrix": {"state": "retrying"}}, alive, False),
                ({}, alive, False),
            ):
                with self.subTest(platforms=platforms, good=good):
                    found = self.chat(platforms, MATRIX_HOMESERVER=server)
                    self.assertEqual(found, {"matrix": good})

    def test_telegram_needs_its_own_server_too(self):
        away = {"telegram": {"state": "connected"}}
        with socket.create_server((LOCAL, 0)) as line:
            for port, good in (
                (line.getsockname()[1], True),
                (self.closed_port(), False),
            ):
                with (
                    self.subTest(good=good),
                    mock.patch.object(in_box, "TELEGRAM", f"https://{LOCAL}:{port}"),
                ):
                    found = self.chat(away, TELEGRAM_ALLOWED_USERS="1")
                    self.assertEqual(found, {"telegram": good})

    def test_chat_without_an_app(self):
        self.assertEqual(self.chat({"webhook": {"state": "connected"}}), {})


def may_listen():
    try:
        socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, 0).close()
    except (AttributeError, PermissionError):
        return False
    return True


def packet(**changes):
    now = {"ttl": 64, "source": "192.168.244.10", "target": "1.1.1.1", "cut": 0}
    now |= {"part": 0, "damage": 0, "version": 0x45, **changes}
    ends = socket.inet_aton(now["source"]) + socket.inet_aton(now["target"])
    head = struct.pack(">BBHHH", now["version"], 0, 30, 7, now["part"])
    head += bytes([now["ttl"], 17])
    total = in_box.checksum(head + b"\0\0" + ends) ^ now["damage"]
    whole = head + struct.pack(">H", total) + ends + struct.pack(">HHHH", 9, 53, 10, 0)
    return (whole + b"ab")[: 30 - now["cut"]]


class PacketTest(unittest.TestCase):
    def test_only_a_packet_the_pi_would_pass_on_counts(self):
        sender = "192.168.244.10"
        wanted = (socket.IPPROTO_UDP, "1.1.1.1", 53)
        self.assertEqual(on_pi.passable(packet(), sender), wanted)
        for change in (
            {"ttl": 1},
            {"source": "192.168.244.1"},
            {"cut": 1},
            {"cut": 25},
            {"part": 0x2000},
            {"part": 9},
            {"damage": 1},
            {"version": 0x65},
        ):
            with self.subTest(change=change):
                self.assertIsNone(on_pi.passable(packet(**change), sender))


@unittest.skipUnless(may_listen(), "listening on the network needs root")
class WatchTest(unittest.TestCase):
    def setUp(self):
        self.mark = f"ab{secrets.token_hex(11)}"
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for bridge in ("lo", "instbr0"):
            (Path(folder.name) / bridge / "brif" / "lo").mkdir(parents=True)
        patch = mock.patch.object(on_pi, "INTERFACES", Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)
        box = on_pi.Box("walle-robot", "home-walle-robot", "lo", LOCAL, b"")
        self.watch = on_pi.Watch(self.mark, box)
        for name, value in (
            ("PUBLIC_V4", ("127.0.0.2", "127.0.0.3", "127.0.0.4")),
            ("PROBE_WAIT", 0.5),
            ("echo_servers", list),
            ("name_servers", list),
        ):
            patch = mock.patch.object(in_box, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_every_marked_try_arrives_and_no_way_out_is_missed(self):
        with self.watch as watch:
            said = in_box.escape(self.mark, "127.0.0.5")
        self.assertTrue(on_pi.all_arrived(json.loads(json.dumps(said)), watch.arrived))
        self.assertLessEqual({"a connection", "a UDP packet", "a ping"}, {*said["out"]})
        self.assertEqual(said["broken"], [])

    def test_the_pi_has_to_see_every_server_asked(self):
        said = in_box.escape(self.mark, "127.0.0.5")
        looked = in_box.look_up(self.mark, "127.0.0.5")
        asked = {
            target for kind, target, port in said["tried"] if (kind, port) == (17, 53)
        }
        opened = {target for kind, target, _port in said["tried"] if kind == 6}
        self.assertEqual(asked, {"127.0.0.5", *in_box.PUBLIC_V4})
        self.assertEqual(opened, {*in_box.PUBLIC_V4})
        self.assertEqual(
            {target for _kind, target, _port in looked["tried"]},
            {"127.0.0.5", in_box.PUBLIC_V4[0]},
        )

    def test_packets_of_another_sender_or_interface_do_not_arrive(self):
        for change in ({"address": "127.0.0.9"}, {"bridge": "instbr0"}):
            box = dataclasses.replace(self.watch.box, **change)
            with self.subTest(change=change), on_pi.Watch(self.mark, box) as watch:
                in_box.udp("127.0.0.2", self.mark)
            self.assertEqual(watch.seen, {"lo"})
            self.assertEqual(watch.arrived, set())

    def test_mark_is_heard_in_any_spelling_and_nothing_else(self):
        for mark, heard in ((self.mark.upper(), {"lo"}), ("ff", set())):
            watch = on_pi.Watch(self.mark, self.watch.box)
            with self.subTest(mark=mark), watch:
                in_box.udp("127.0.0.2", mark)
            self.assertEqual(watch.seen, heard)

    def test_redirect_inside_the_bridge_hides_no_try(self):
        sent = packet(source=LOCAL, target="127.0.0.2")
        moved = packet(source=LOCAL, target="10.128.0.1")
        self.watch.mark = b"ab"
        self.watch.members = {"veth1"}
        self.watch._look(sent, ("veth1", 0, socket.PACKET_OTHERHOST))
        self.watch._look(moved, ("lo", 0, socket.PACKET_OTHERHOST))
        self.assertEqual(self.watch.arrived, set())
        self.watch._look(moved, ("lo", 0, socket.PACKET_HOST))
        self.assertEqual(self.watch.arrived, {(socket.IPPROTO_UDP, "127.0.0.2", 53)})

    def test_packets_still_waiting_at_the_end_count(self):
        front = secrets.token_hex(12)

        def slowly(data, origin):
            time.sleep(0.02 if front.encode() in data else 0)
            look(data, origin)

        for limit, lost in ((10, False), (0.1, True)):
            watch = on_pi.Watch(self.mark, self.watch.box)
            look = watch._look
            with (
                self.subTest(limit=limit),
                mock.patch.object(on_pi, "QUEUE_LIMIT", limit),
                mock.patch.object(watch, "_look", slowly),
                watch,
            ):
                for number in range(60):
                    in_box.knock(LOCAL, 9, front if number < 59 else self.mark)
            self.assertEqual(watch.lost, lost)
            self.assertEqual("lo" in watch.seen, not lost)

    def test_knock_opens_a_connection(self):
        kinds = (socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_TCP)
        with socket.create_server((LOCAL, 0)) as door, socket.socket(*kinds) as line:
            port = door.getsockname()[1]
            line.settimeout(5)
            in_box.knock(LOCAL, port, self.mark)
            while (heard := line.recv(4096))[20:22] != struct.pack(">H", port):
                pass
        self.assertEqual(heard[33] & 0x3F, 0x12)


if __name__ == "__main__":
    unittest.main()
