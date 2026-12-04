"""Consent-based file exchange with bounded streaming and atomic saves."""
import json
import os
import queue
import tempfile
import threading
from pathlib import Path

CHUNK = 16_384
MAX_BYTES = 100 * 1024 * 1024


class FileTransfer:
    def __init__(self, session):
        self.session = session
        self.lock = threading.RLock()
        self.outbound = None
        self.sending = False
        self.inbound = None
        self.offer = None

    def event(self, kind, detail):
        self.session.events.put((kind, (self.session, detail)), timeout=2)

    def send_file(self, path):
        with self.lock:
            if self.outbound is not None:
                raise ValueError("A file offer or transfer is already active.")
            path = Path(path)
            if not path.is_file():
                raise ValueError("Select a regular file.")
            size = path.stat().st_size
            if size > MAX_BYTES:
                raise ValueError("Files can be up to 100 MiB.")
            self.outbound = (path, size)
            try:
                self.session.controls.put_nowait((b"O", json.dumps([path.name, size]).encode()))
            except queue.Full:
                self.outbound = None
                raise ValueError("Connection busy. Try again.") from None

    def answer(self, destination=None):
        with self.lock:
            if self.offer is None or self.session.closed.is_set():
                return
            _, size = self.offer
            self.offer = None
            if destination:
                destination = Path(destination)
                try:
                    handle = tempfile.NamedTemporaryFile(
                        mode="wb", prefix=".transfer-", dir=destination.parent, delete=False)
                except OSError as error:
                    self.session.controls.put_nowait((b"D", b"no"))
                    raise ValueError(f"Could not open the save location: {error}") from error
                self.inbound = [handle, Path(handle.name), destination, size]
            self.session.controls.put_nowait((b"D", b"yes" if destination else b"no"))

    def packet(self, kind, data):
        with self.lock:
            if self.session.closed.is_set():
                return
            if kind == b"O":
                name, size = json.loads(data)
                if (not isinstance(name, str) or not name or len(name) > 255
                        or type(size) is not int or not 0 <= size <= MAX_BYTES):
                    raise ValueError("Invalid file offer.")
                if self.offer or self.inbound:
                    raise ValueError("Duplicate file offer.")
                name = "".join(ch for ch in name.replace("\\", "/").split("/")[-1]
                               if ch.isprintable())
                if name in ("", ".", ".."):
                    name = "download"
                self.offer = name, size
                self.event("file_offer", self.offer)
            elif kind == b"D":
                if not self.outbound or self.sending or data not in (b"yes", b"no"):
                    raise ValueError("Unexpected file response.")
                if data == b"yes":
                    self.sending = True
                    threading.Thread(target=self.stream, args=self.outbound, daemon=True).start()
                else:
                    self.outbound = None
                    self.event("file_note", "File offer declined.")
            elif kind in (b"B", b"E"):
                self.receive(kind, data)
            elif kind == b"F":
                if self.outbound is None or not self.sending or data not in (b"1", b"0"):
                    raise ValueError("Unexpected receipt.")
                name = self.outbound[0].name
                self.outbound = None
                self.sending = False
                self.event("file_note", f"Delivered {name}" if data == b"1" else f"Peer could not save {name}")

    def enqueue(self, kind, data=b""):
        while not self.session.closed.is_set():
            try:
                self.session.outgoing_files.put((kind, data), timeout=0.2)
                return True
            except queue.Full:
                continue
        return False

    def stream(self, path, size):
        try:
            with path.open("rb") as source:
                remaining = size
                while remaining:
                    block = source.read(min(remaining, CHUNK))
                    if not block:
                        raise OSError("The source file changed during transfer.")
                    if not self.enqueue(b"B", block):
                        return
                    remaining -= len(block)
            self.enqueue(b"E")
        except OSError as error:
            if not self.session.closed.is_set():
                self.event("file_note", f"Transfer interrupted: {error}")
                self.session.close()

    def receive(self, kind, data):
        if self.inbound is None:
            raise ValueError("File arrived without approval.")
        handle, temporary, destination, remaining = self.inbound
        if kind == b"B":
            if not data or len(data) > remaining:
                raise ValueError("File exceeded its announced size.")
            handle.write(data)
            self.inbound[3] -= len(data)
            return
        if remaining:
            raise ValueError("Incomplete file.")
        try:
            handle.close()
            os.replace(temporary, destination)
        except OSError as error:
            self.cleanup()
            self.event("file_note", f"Save failed: {error}")
            self.session.controls.put_nowait((b"F", b"0"))
        else:
            self.inbound = None
            self.event("file_note", f"Saved {destination.name}")
            self.session.controls.put_nowait((b"F", b"1"))

    def cleanup(self):
        with self.lock:
            if self.inbound:
                handle, temporary, _, _ = self.inbound
                self.inbound = None
                try:
                    handle.close()
                finally:
                    temporary.unlink(missing_ok=True)
