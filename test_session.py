import queue
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from session import HEARTBEAT_INTERVAL, SESSION_TIMEOUT, Session


class SessionTests(unittest.TestCase):
    def setUp(self):
        left, right = socket.socketpair()
        self.host = Session(left, True, queue.Queue())
        self.client = Session(right, False, queue.Queue())
        self.workers = []
        for session in (self.host, self.client):
            session.conn.settimeout(5)
            for task in (session.read, session.write):
                worker = threading.Thread(target=task)
                worker.start()
                self.workers.append(worker)

    def tearDown(self):
        self.host.close()
        self.client.close()
        for worker in self.workers:
            worker.join(3)
            self.assertFalse(worker.is_alive())

    def event(self, session, kind):
        event, (source, detail) = session.events.get(timeout=3)
        self.assertIs(source, session)
        self.assertEqual(event, kind)
        return detail

    def test_all_media_packet_routes(self):
        self.client.send(b"C", b"hello")
        self.assertEqual(self.event(self.host, "chat"), "hello")
        self.client.send(b"I", b'["release"]')
        self.assertEqual(self.event(self.host, "input"), ["release"])
        self.host.outgoing_frame.put((b"J", b"screen frame"))
        self.assertEqual(self.client.incoming_frame.get(timeout=2), b"screen frame")
        self.client.outgoing_video.put((b"V", b"camera frame"))
        self.assertEqual(self.host.incoming_video.get(timeout=2), b"camera frame")
        self.host.outgoing_video.put((b"V", b"other camera frame"))
        self.assertEqual(self.client.incoming_video.get(timeout=2), b"other camera frame")
        self.client.outgoing_audio.put((b"A", bytes(640)))
        self.assertEqual(self.host.incoming_audio.get(timeout=2), bytes(640))
        self.host.outgoing_audio.put((b"A", bytes([42]) * 640))
        self.assertEqual(self.client.incoming_audio.get(timeout=2), bytes([42]) * 640)

    def test_file_acceptance_in_both_directions(self):
        with tempfile.TemporaryDirectory() as directory:
            for sender, receiver, data in ((self.host, self.client, bytes(range(256)) * 300),
                                            (self.client, self.host, b"")):
                source, destination = (Path(directory) / name for name in ("source.bin", "copy.bin"))
                source.write_bytes(data)
                sender.files.send_file(source)
                self.assertEqual(self.event(receiver, "file_offer"), (source.name, len(data)))
                receiver.files.answer(destination)
                self.assertEqual(self.event(receiver, "file_note"), "Saved copy.bin")
                self.assertEqual(self.event(sender, "file_note"), "Delivered source.bin")
                self.assertEqual(destination.read_bytes(), data)

    def test_file_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "private.bin"
            source.write_bytes(b"data")
            self.host.files.send_file(source)
            self.event(self.client, "file_offer")
            self.client.files.answer()
            self.assertEqual(self.event(self.host, "file_note"), "File offer declined.")
            self.assertEqual(list(Path(directory).iterdir()), [source])

    def test_unapproved_file_data_disconnects(self):
        self.host.outgoing_files.put((b"B", b"unapproved"))
        self.assertTrue(self.client.closed.wait(2))

    def test_disconnected_transfer_leaves_no_partial_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "target.bin"
            self.client.files.offer = ("target.bin", 10)
            self.client.files.answer(path)
            self.client.close()
            self.assertEqual(list(Path(directory).iterdir()), [])



class StartupStabilityTests(unittest.TestCase):
    def test_delayed_peer_start_over_tcp(self):
        # Real TCP sockets: simulate one approved peer taking over 8 seconds
        # to start its session workers, as can happen with desktop imports.
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            client_socket = socket.create_connection(listener.getsockname())
            host_socket, _ = listener.accept()
        host = Session(host_socket, True, queue.Queue())
        client = Session(client_socket, False, queue.Queue())
        for session in (host, client):
            session.audio = lambda: None
            session.camera = lambda: None
            session.capture = lambda: None
        try:
            client.start()
            self.assertEqual(client.conn.gettimeout(), SESSION_TIMEOUT)
            self.assertGreater(SESSION_TIMEOUT, HEARTBEAT_INTERVAL)
            self.assertFalse(client.closed.wait(9))
            host.start()
            client.send(b"C", b"still connected")
            event, (source, message) = host.events.get(timeout=3)
            self.assertEqual((event, source, message), ("chat", host, "still connected"))
            self.assertFalse(host.closed.is_set())
            self.assertFalse(client.closed.is_set())
        finally:
            client.close()
            host.close()

    def test_disconnect_reason_preserved(self):
        left, right = socket.socketpair()
        session = Session(left, False, queue.Queue())
        worker = threading.Thread(target=session.read)
        worker.start()
        try:
            right.close()
            self.assertTrue(session.closed.wait(3))
            self.assertIn("Peer disconnected", session.disconnect_reason)
            reason = session.disconnect_reason
            session.close("second reason")
            self.assertEqual(session.disconnect_reason, reason)
        finally:
            session.close()
            right.close()
            worker.join(3)
        self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
