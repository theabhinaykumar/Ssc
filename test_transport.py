import socket
import threading
import unittest

from transport import client_handshake, host_handshake, new_code, pack, receive, tailnet_ip


class TransportTest(unittest.TestCase):
    def exchange(self, accept, valid=True):
        host, client = socket.socketpair()
        approvals = []
        result = []
        code = new_code()

        def approve():
            approvals.append(True)
            return accept

        with host, client:
            worker = threading.Thread(
                target=lambda: result.append(host_handshake(host, code, approve)))
            worker.start()
            self.assertEqual(client_handshake(client, code if valid else new_code()), accept and valid)
            worker.join(2)
            self.assertFalse(worker.is_alive())
            self.assertEqual(result, [accept and valid])
        self.assertEqual(bool(approvals), valid)

    def test_approve(self):
        self.exchange(True)

    def test_reject(self):
        self.exchange(False)

    def test_invalid_invite_does_not_prompt(self):
        self.exchange(True, valid=False)

    def test_packet_bounds_and_disconnect(self):
        sender, receiver = socket.socketpair()
        with sender, receiver:
            sender.sendall(pack(b"C", b"Hello"))
            self.assertEqual(receive(receiver), (b"C", b"Hello"))
            with self.assertRaises(ValueError):
                pack(b"A", bytes(641))
            sender.close()
            with self.assertRaises(EOFError):
                receive(receiver)

    def test_tailnet_address(self):
        self.assertEqual(tailnet_ip("100.100.100.1"), "100.100.100.1")
        with self.assertRaises(ValueError):
            tailnet_ip("192.168.1.1")


if __name__ == "__main__":
    unittest.main()
