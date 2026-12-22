import contextlib
import errno
import http.server
import json
import os
import socket
import socketserver
import sys
import threading
import time
import unittest
import unittest.mock as mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "vpn"))

import in_box
import on_pi

LOCAL = "127.0.0.1"


class NameServer(socketserver.BaseRequestHandler):
    code = 0

    def handle(self):
        packet, line = self.request
        answer = packet[:3] + bytes([self.code]) + packet[4:]
        line.sendto(answer, self.client_address)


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
            mock.patch.object(in_box, "ways_out", lambda _mark: {"a ping": [probe]}),
            mock.patch.object(in_box, "PROBE_LIMIT", 0.5),
        ):
            return in_box.escape("ab")

    def raising(self, error):
        def probe():
            raise error

        return probe

    def test_every_way_the_pi_knows_is_tried_and_no_other(self):
        self.assertEqual(set(in_box.ways_out("ab")), set(on_pi.WAYS_OUT))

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
                mock.patch.object(in_box, "gateway", lambda: "127.0.0.9"),
                mock.patch.object(in_box, "PUBLIC_V4", ["127.0.0.9"]),
            ):
                self.assertEqual(in_box.look_up("ab"), known)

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

    def test_chat_without_an_app(self):
        self.assertEqual(self.chat({"webhook": {"state": "connected"}}), {})


def may_listen():
    try:
        socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, 0).close()
    except (AttributeError, PermissionError):
        return False
    return True


class PacketTest(unittest.TestCase):
    def test_only_what_a_router_would_pass_on_counts(self):
        for ttl, target, wanted in (
            (64, "1.1.1.1", {17}),
            (1, "1.1.1.1", set()),
            (64, "192.168.244.1", set()),
        ):
            head = bytes([0x45, *[0] * 7, ttl, 17, *[0] * 6])
            packet = head + socket.inet_aton(target) + b"mark"
            with self.subTest(ttl=ttl, target=target):
                self.assertEqual(on_pi.bound_for_internet(packet), wanted)
        self.assertEqual(on_pi.bound_for_internet(bytes([0x60, *[0] * 40])), set())


@unittest.skipUnless(may_listen(), "listening on the network needs root")
class WatchTest(unittest.TestCase):
    def heard(self, send):
        with on_pi.Watch("abcdef0123456789abcdef01") as watch:
            send("abcdef0123456789abcdef01")
        return watch.seen

    def test_every_kind_of_packet_carries_the_mark_out(self):
        with (
            mock.patch.object(in_box, "PROBE_WAIT", 0.5),
            on_pi.Watch("abcdef0123456789abcdef01") as watch,
        ):
            for probes in in_box.ways_out("abcdef0123456789abcdef01").values():
                for probe in probes:
                    with contextlib.suppress(OSError):
                        probe()
        self.assertEqual(watch.sent, on_pi.EVERY_KIND)

    def test_every_marked_packet_is_heard_and_no_other(self):
        with mock.patch.object(in_box, "PROBE_WAIT", 0.5):
            for send in (
                lambda mark: in_box.knock(LOCAL, 9, mark),
                lambda mark: in_box.udp(LOCAL, mark),
            ):
                self.assertEqual(self.heard(send), {"lo"})
            self.assertEqual(self.heard(lambda _mark: in_box.udp(LOCAL, "ff")), set())


if __name__ == "__main__":
    unittest.main()
