from __future__ import annotations

import os
import socket
import unittest

from scripts.household.screen.kiosk import caller
from tests.household.screen import _bench as bench

HOST = "127.0.0.1"


class SocketTable(unittest.TestCase):
    def setUp(self) -> None:
        self.listener = socket.create_server((HOST, 0))
        self.addCleanup(self.listener.close)
        self.port = self.listener.getsockname()[1]

    def test_own_connection_belongs_to_this_user(self) -> None:
        with socket.create_connection((HOST, self.port)) as link:
            self.assertEqual(caller.uid(link.getsockname(), HOST, self.port), os.getuid())

    def test_the_listening_end_is_not_taken_for_the_caller(self) -> None:
        with socket.create_connection((HOST, self.port)) as link:
            self.assertIsNone(caller.uid((HOST, self.port), HOST, link.getsockname()[1] + 1))

    def test_connection_that_does_not_exist_has_no_owner(self) -> None:
        self.assertIsNone(caller.uid((HOST, bench.free_port()), HOST, self.port))

    def test_address_that_is_none_has_no_owner(self) -> None:
        self.assertIsNone(caller.uid(("not an address", 1), HOST, self.port))
        self.assertIsNone(caller.uid(("::1", 1), HOST, self.port))
