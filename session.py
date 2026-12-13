"""Session workers. Each direction uses one writer to preserve packet framing."""
import json
import queue
import socket
import struct
import threading
import time

from file_transfer import FileTransfer
from screen_view import encode_screen
from link_monitor import LinkMonitor, stream_profile
from transport import pack, receive

HEARTBEAT_INTERVAL = 2
SESSION_TIMEOUT = 30


class Session:
    def __init__(self, conn, host, events):
        self.conn, self.host, self.events = conn, host, events
        self.closed = threading.Event()
        self.close_lock = threading.Lock()
        self.disconnect_reason = None
        self.link = LinkMonitor()
        self.ending = threading.Event()
        self.peer_ended = False
        self.probe_replies = queue.Queue(4)
        self.controls = queue.Queue(128)
        self.outgoing_audio = queue.Queue(8)
        self.incoming_audio = queue.Queue(8)
        self.outgoing_frame = queue.Queue(1)
        self.incoming_frame = queue.Queue(1)
        self.outgoing_video = queue.Queue(1)
        self.incoming_video = queue.Queue(1)
        self.outgoing_files = queue.Queue(4)
        self.camera_enabled = threading.Event()
        self.files = FileTransfer(self)
        self.mic = True
        self.sharing = True
        self.screen_hd = False
        self.controlling = True

    @staticmethod
    def offer(target, item):
        try:
            target.put_nowait(item)
        except queue.Full:
            pass

    def start(self):
        self.conn.settimeout(SESSION_TIMEOUT)
        self.conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        for task in (self.read, self.write, self.audio, self.camera, *((self.capture,) if self.host else ())):
            threading.Thread(target=task, daemon=True).start()

    def close(self, reason=None):
        with self.close_lock:
            if self.closed.is_set():
                return
            self.disconnect_reason = reason or "Session ended."
            self.closed.set()
        try:
            self.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.conn.close()
        self.files.cleanup()

    def send(self, kind, payload):
        if kind == b'I':
            try:
                self.controls.put_nowait((kind, payload))
            except queue.Full:
                self.close('Input queue overloaded; session ended safely.')
        else:
            self.offer(self.controls, (kind, payload))

    def end_gracefully(self):
        self.ending.set()
        self.closed.wait(.25)
        self.close()

    def send_packet(self, kind, payload=b''):
        packet = pack(kind, payload)
        start = time.monotonic()
        self.conn.sendall(packet)
        self.link.tx += len(packet)
        if kind == b'J' and payload:
            self.link.frames += 1
            self.link.send_ms = .7 * self.link.send_ms + .3 * (time.monotonic() - start) * 1000

    def write(self):
        last = time.monotonic()
        probe = 0
        try:
            while not self.closed.is_set():
                if self.ending.is_set():
                    self.send_packet(b'X')
                    self.close()
                    return
                now = time.monotonic()
                if now - probe >= 1:
                    self.send_packet(b'Q', struct.pack('!d', now))
                    probe = now
                try:
                    reply = self.probe_replies.get_nowait()
                    self.send_packet(b'R', reply)
                except queue.Empty:
                    pass
                for source in (self.controls, self.outgoing_audio, self.outgoing_video,
                               self.outgoing_frame, self.outgoing_files):
                    try:
                        kind, payload = source.get_nowait()
                    except queue.Empty:
                        continue
                    self.send_packet(kind, payload)
                    last = time.monotonic()
                if time.monotonic() - last >= HEARTBEAT_INTERVAL:
                    self.send_packet(b"P")
                    last = time.monotonic()
                self.closed.wait(0.008)
        except (OSError, ValueError) as error:
            self.close(f"Send failed: {type(error).__name__}: {error}")

    def read(self):
        try:
            while not self.closed.is_set():
                kind, payload = receive(self.conn)
                self.link.rx += 5 + len(payload)
                if kind == b"X":
                    self.peer_ended = True
                    self.close("Peer ended the session.")
                    return
                if kind == b"Q" and len(payload) == 8:
                    self.offer(self.probe_replies, payload)
                elif kind == b"R" and len(payload) == 8:
                    self.link.reply(struct.unpack("!d", payload)[0])
                elif kind == b"C":
                    self.events.put(("chat", (self, payload.decode("utf-8", "replace"))), timeout=2)
                elif kind == b"A" and len(payload) == 640:
                    self.offer(self.incoming_audio, payload)
                elif kind == b"V":
                    self.latest(self.incoming_video, payload)
                elif kind in (b"O", b"D", b"B", b"E", b"F"):
                    self.files.packet(kind, payload)
                elif kind == b"J" and not self.host:
                    self.latest(self.incoming_frame, payload)
                    if payload:
                        self.link.frames += 1
                elif kind == b"I" and self.host:
                    self.events.put(("input", (self, json.loads(payload))), timeout=2)
                elif kind != b"P":
                    raise ValueError("Unexpected session packet.")
        except (OSError, EOFError, TypeError, ValueError, queue.Full, RecursionError) as error:
            self.close(f"Receive failed: {type(error).__name__}: {error}")

    @staticmethod
    def latest(target, item):
        try:
            target.get_nowait()
        except queue.Empty:
            pass
        target.put_nowait(item)

    def camera(self):
        while not self.closed.is_set():
            if not self.camera_enabled.wait(0.2):
                continue
            device = None
            try:
                import cv2

                device = cv2.VideoCapture(0)
                if not device.isOpened():
                    raise OSError("Could not open the default webcam.")
                device.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                device.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                while self.camera_enabled.is_set() and not self.closed.is_set():
                    success, frame = device.read()
                    if not success:
                        raise OSError("Could not read the webcam.")
                    height, width = frame.shape[:2]
                    scale = min(1, 640 / width, 480 / height)
                    if scale < 1:
                        frame = cv2.resize(frame, (max(1, int(width * scale)), max(1, int(height * scale))))
                    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 55])
                    if ok and data.nbytes <= 256_000 and self.camera_enabled.is_set():
                        self.latest(self.outgoing_video, (b"V", data.tobytes()))
                    self.closed.wait(0.1)
            except Exception as error:
                self.camera_enabled.clear()
                if not self.closed.is_set():
                    self.events.put(("camera_error", (self, str(error))))
            finally:
                if device is not None:
                    device.release()
                self.latest(self.outgoing_video, (b"V", b""))


    def capture(self):
        try:
            from mss import mss
            from PIL import Image

            with mss() as screen:
                monitor = screen.monitors[1]
                previously_shared = True
                while not self.closed.is_set():
                    if not self.sharing:
                        if previously_shared:
                            self.latest(self.outgoing_frame, (b"J", b""))
                        previously_shared = False
                        self.closed.wait(0.1)
                        continue
                    previously_shared = True
                    fps, budget, scale = stream_profile(self.link.state())
                    if self.outgoing_frame.empty():
                        shot = screen.grab(monitor)
                        picture = Image.frombytes("RGB", shot.size, shot.rgb)
                        if scale < 1:
                            limit = (1920, 1080) if self.screen_hd else (1280, 800)
                            if picture.height > picture.width:
                                limit = limit[::-1]
                            picture.thumbnail(tuple(max(1, int(n * scale)) for n in limit))
                        frame = encode_screen(picture, self.screen_hd, max_bytes=budget)
                        if frame is not None:
                            self.offer(self.outgoing_frame, (b"J", frame))
                    self.closed.wait(1 / fps)
        except Exception as error:
            if not self.closed.is_set():
                self.sharing = False
                self.latest(self.outgoing_frame, (b"J", b""))
                self.events.put(("screen_error", (self, str(error))))

    def audio(self):
        def input_callback(indata, frames, timing, status):
            if self.mic:
                self.offer(self.outgoing_audio, (b"A", bytes(indata)))

        def output_callback(outdata, frames, timing, status):
            try:
                outdata[:] = self.incoming_audio.get_nowait()
            except queue.Empty:
                outdata[:] = bytes(len(outdata))

        try:
            import sounddevice as sd

            settings = dict(samplerate=16000, blocksize=320, channels=1, dtype="int16")
            with sd.RawInputStream(callback=input_callback, **settings), \
                    sd.RawOutputStream(callback=output_callback, **settings):
                self.closed.wait()
        except Exception as error:
            if not self.closed.is_set():
                self.events.put(("audio_error", (self, str(error))))
