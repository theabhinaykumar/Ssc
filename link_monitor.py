"""Connection observations and conservative adaptive capture settings."""
import time

def link_state(rtt_ms, age, send_ms=0):
    if age >= 6 or (rtt_ms is not None and rtt_ms >= 650):
        return "red"
    if rtt_ms is None or age >= 3 or rtt_ms >= 180 or send_ms >= 100:
        return "yellow"
    return "green"

def stream_profile(state):
    # Target FPS, maximum encoded frame size, resolution scale.
    return {"green": (20, 1_000_000, 1.0),
            "yellow": (12, 250_000, .75),
            "red": (5, 100_000, .5)}[state]

class LinkMonitor:
    def __init__(self):
        self.started = time.monotonic()
        self.last_reply = self.started
        self.rtt_ms = None
        self.send_ms = 0
        self.rx = self.tx = 0
        self.sample_at = self.started
        self.sample_rx = self.sample_tx = 0
        self.rate = (0.0, 0.0)
        self.frames = 0
        self.sample_frames = 0
        self.fps = 0.0

    def reply(self, sent):
        now = time.monotonic()
        if 0 <= now - sent <= 30:
            measured = (now - sent) * 1000
            self.rtt_ms = measured if self.rtt_ms is None else .65 * self.rtt_ms + .35 * measured
            self.last_reply = now

    def state(self):
        return link_state(self.rtt_ms, time.monotonic() - self.last_reply, self.send_ms)

    def snapshot(self):
        now = time.monotonic()
        elapsed = now - self.sample_at
        if elapsed >= 1:
            self.rate = ((self.rx - self.sample_rx) * 8 / elapsed / 1_000_000,
                         (self.tx - self.sample_tx) * 8 / elapsed / 1_000_000)
            self.fps = (self.frames - self.sample_frames) / elapsed
            self.sample_at = now
            self.sample_rx, self.sample_tx, self.sample_frames = self.rx, self.tx, self.frames
        return self.state(), self.rtt_ms, *self.rate, self.fps
