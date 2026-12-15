"""TopBar bridge: state on connect, pushes on change, focus commands, privacy switch."""
import json
import time
import uuid

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalSocket

from obsidian.services.focus import Phase
from obsidian.ui.bar_bridge import BarBridge
from obsidian.ui.hub import Hub


class FakeQuote(QObject):
    quote_changed = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.text = "Lock in. One more session."
        self.rotations = 0

    def current_quote(self):
        return self.text, "behind"

    def rotate(self, force=False):
        self.rotations += 1
        self.text = f"Quote #{self.rotations}"
        self.quote_changed.emit(self.text, "behind")


class FakeWindow:
    def __init__(self):
        self.shown = 0
        self.page = None
        self.page_widgets = {"dashboard": None, "focus": None, "analytics": None}

    def show_and_raise(self):
        self.shown += 1

    def navigate(self, key):
        self.page = key


def wait_until(qapp, cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


class Client:
    def __init__(self, qapp, name):
        self.qapp = qapp
        self.sock = QLocalSocket()
        self.buf = b""
        self.messages = []
        self.sock.readyRead.connect(self._read)
        self.sock.connectToServer(name)
        assert self.sock.waitForConnected(2000)

    def _read(self):
        self.buf += bytes(self.sock.readAll())
        while b"\n" in self.buf:
            line, _, self.buf = self.buf.partition(b"\n")
            self.messages.append(json.loads(line))

    def send(self, msg):
        self.sock.write(json.dumps(msg).encode() + b"\n")
        self.sock.flush()

    def wait(self, cond, timeout=3.0):
        assert wait_until(self.qapp, lambda: any(cond(m) for m in self.messages), timeout)
        return [m for m in self.messages if cond(m)][-1]


@pytest.fixture
def bridge(qapp, ctx):
    hub = Hub(ctx)
    quote = FakeQuote()
    win = FakeWindow()
    b = BarBridge(ctx, hub, win, quote, name=f"OBSIDIAN-bar-test-{uuid.uuid4().hex[:8]}")
    b.test_quote, b.test_window = quote, win
    yield b
    b.stop()


def test_state_on_connect(qapp, bridge, ctx):
    assert bridge.listening
    c = Client(qapp, bridge.name)
    m = c.wait(lambda m: m["type"] == "state")
    assert m["protocol"] == 1
    assert m["focus"]["phase"] == "focus" and m["focus"]["running"] is False
    assert m["focus"]["ends_at"] is None
    assert m["quote"] == {"text": "Lock in. One more session.", "mood": "behind"}
    assert m["stats"]["target_minutes"] == float(ctx.settings.get("daily_focus_target_minutes"))
    assert m["stats"]["today_minutes"] == 0


def test_focus_commands_and_pushes(qapp, bridge, ctx):
    c = Client(qapp, bridge.name)
    c.wait(lambda m: m["type"] == "state")
    c.send({"cmd": "focus.start"})
    m = c.wait(lambda m: m["focus"]["running"])
    assert ctx.focus.running
    assert m["focus"]["ends_at"] == pytest.approx(time.time() + ctx.focus.remaining(), abs=2)
    time.sleep(0.05)  # Windows' clock moves in ~16 ms steps: pausing within one leaves elapsed at exactly 0
    c.send({"cmd": "focus.toggle"})
    c.wait(lambda m: not m["focus"]["running"] and m["focus"]["elapsed"] > 0)
    assert not ctx.focus.running
    c.send({"cmd": "focus.skip"})
    c.wait(lambda m: m["focus"]["phase"] == Phase.SHORT_BREAK.value)
    c.send({"cmd": "focus.reset"})
    c.send({"cmd": "quote.next"})
    c.wait(lambda m: m["quote"] and m["quote"]["text"] == "Quote #1")
    assert bridge.test_quote.rotations == 1


def test_open_and_ignores_garbage(qapp, bridge):
    c = Client(qapp, bridge.name)
    c.wait(lambda m: m["type"] == "state")
    c.sock.write(b"not json\n{\"cmd\": \"rm -rf\"}\n[1,2]\n")
    c.send({"cmd": "open", "page": "focus"})
    assert wait_until(qapp, lambda: bridge.test_window.shown == 1)
    assert bridge.test_window.page == "focus"
    c.send({"cmd": "open", "page": "../../etc"})
    assert wait_until(qapp, lambda: bridge.test_window.shown == 2)
    assert bridge.test_window.page == "focus"  # unknown pages are not navigated to


def test_recorded_session_updates_stats(qapp, bridge, ctx):
    c = Client(qapp, bridge.name)
    c.wait(lambda m: m["type"] == "state")
    ctx.settings.set("focus_minutes", 25)
    ctx.focus._clock = lambda: 1000.0
    ctx.focus.start()
    ctx.focus._clock = lambda: 1000.0 + 25 * 60
    ctx.focus.tick()  # completes the phase and records 25 minutes
    m = c.wait(lambda m: m["stats"]["today_minutes"] >= 25)
    assert m["stats"]["sessions_today"] == 1 and m["stats"]["completed_today"] == 1


def test_privacy_switch_closes_the_pipe(qapp, bridge, ctx):
    c = Client(qapp, bridge.name)
    c.wait(lambda m: m["type"] == "state")
    ctx.settings.set("bar_bridge", False)
    assert not bridge.listening
    assert wait_until(qapp, lambda: c.sock.state() == QLocalSocket.LocalSocketState.UnconnectedState)
    probe = QLocalSocket()
    probe.connectToServer(bridge.name)
    assert not probe.waitForConnected(300)
    ctx.settings.set("bar_bridge", True)
    assert bridge.listening


def test_oversized_message_drops_client(qapp, bridge):
    c = Client(qapp, bridge.name)
    c.wait(lambda m: m["type"] == "state")
    c.sock.write(b"x" * 40000)
    c.sock.flush()
    assert wait_until(qapp, lambda: c.sock.state() == QLocalSocket.LocalSocketState.UnconnectedState)
