import queue
import socket
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app import App

from link_monitor import LinkMonitor, link_state, stream_profile
from session import Session
from transport import client_handshake, new_code, normalize_code


class NetworkTests(unittest.TestCase):
    def test_keys(self):
        for _ in range(20):
            self.assertRegex(new_code(), r"^[0-9]{10}$")
        self.assertEqual(normalize_code("AbCdEf1234"), "abcdef1234")
        for key in ("short", "012345678!", "a"*33, "abcdefghé1"):
            with self.assertRaises(ValueError):
                normalize_code(key)

    def test_network_states_and_profiles(self):
        self.assertEqual(link_state(50, 0), "green")
        self.assertEqual(link_state(200, 0), "yellow")
        self.assertEqual(link_state(50, 7), "red")
        self.assertEqual(link_state(800, 0), "red")
        self.assertEqual(link_state(50, 0, 150), "yellow")
        self.assertGreater(stream_profile("green")[0], stream_profile("yellow")[0])
        self.assertGreater(stream_profile("yellow")[1], stream_profile("red")[1])

    def test_probes_and_explicit_end(self):
        left, right = socket.socketpair()
        host = Session(left, True, queue.Queue())
        viewer = Session(right, False, queue.Queue())
        workers = []
        for session in (host, viewer):
            session.conn.settimeout(5)
            for task in (session.read, session.write):
                worker = threading.Thread(target=task)
                worker.start()
                workers.append(worker)
        try:
            deadline = time.monotonic() + 3
            while (host.link.rtt_ms is None or viewer.link.rtt_ms is None) and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertIsNotNone(host.link.rtt_ms)
            self.assertIsNotNone(viewer.link.rtt_ms)
            self.assertGreater(host.link.tx, 0)
            self.assertGreater(viewer.link.rx, 0)
            viewer.end_gracefully()
            self.assertTrue(host.closed.wait(2))
            self.assertTrue(host.peer_ended)
        finally:
            host.close()
            viewer.close()
            for worker in workers:
                worker.join(3)
                self.assertFalse(worker.is_alive())


    def test_same_key_reconnect_requires_fresh_approval(self):
        events = queue.Queue()
        approvals = []
        fake = SimpleNamespace(events=queue.Queue(),
                               ask=lambda stop, emit, peer: approvals.append(peer) or True)
        stop = threading.Event()
        code = new_code()
        listener = None
        try:
            with patch("app.PORT", 0), patch("app.verify_peer", lambda peer: peer):
                for _ in range(2):
                    worker = threading.Thread(target=App.serve, args=(
                        fake, stop, lambda event, data: events.put((event, data)),
                        "127.0.0.1", code, "127.0.0.1", listener))
                    worker.start()
                    event, (bound, invite) = events.get(timeout=3)
                    self.assertEqual(event, "hosting")
                    self.assertTrue(invite.endswith(code))
                    if listener is not None:
                        self.assertIs(bound, listener)
                    listener = bound
                    with socket.create_connection(listener.getsockname(), timeout=3) as client:
                        self.assertTrue(client_handshake(client, code))
                        self.assertEqual(events.get(timeout=3)[0], "pending")
                        event, session = events.get(timeout=3)
                        self.assertEqual(event, "connected")
                        self.assertEqual(session.approved_peer, "127.0.0.1")
                        session.close()
                    worker.join(3)
                    self.assertFalse(worker.is_alive())
            self.assertEqual(approvals, ["127.0.0.1", "127.0.0.1"])
        finally:
            stop.set()
            if listener is not None:
                listener.close()


if __name__ == "__main__":
    unittest.main()
