import json
import os
import threading
import time
import uuid
from pathlib import Path

import pytest
import zmq
from slsdet import defs
from slsdet.utils import Geometry

from fastcs_mythen.shim.client import RemoteMythen3, ShimUnavailableError
from fastcs_mythen.shim.server import ShimServer


class FakeMythen3:
    def __init__(self):
        self.exptime = 0.1
        self.status = defs.runStatus.IDLE
        self.detsize = Geometry(1280, 1)
        self.fpath = "/tmp"
        self.seen_arg = None

    def getTemperature(self, idx):
        self.seen_arg = idx
        return [40, 41]

    def getHostname(self):
        raise RuntimeError("module 2 not responding")


# ---- against the real server --------------------------------------------


@pytest.fixture
def remote(tmp_path):
    ctx = zmq.Context()
    fake = FakeMythen3()
    addr = f"inproc://client-test-{uuid.uuid4().hex}"

    server = ShimServer(
        fake,
        addr,
        [Path(os.path.realpath(tmp_path))],
        ctx=ctx,
    )

    stop = threading.Event()
    thread = threading.Thread(
        target=server.serve_forever,
        args=(stop,),
        daemon=True,
    )
    thread.start()

    assert server.ready.wait(2)

    det = RemoteMythen3(addr, ctx=ctx)

    yield det, fake, tmp_path

    det.close()
    stop.set()
    thread.join(2)
    ctx.term()


def test_get(remote):
    det, *_ = remote
    assert det.exptime == 0.1


def test_set(remote):
    det, fake, _ = remote
    det.exptime = 0.5
    assert fake.exptime == 0.5


def test_enum_comes_back_as_real_enum(remote):
    det, *_ = remote
    assert det.status == defs.runStatus.IDLE
    assert type(det.status) is defs.runStatus


def test_geometry_has_x_and_y(remote):
    det, *_ = remote
    assert (det.detsize.x, det.detsize.y) == (1280, 1)


def test_call_sends_real_enum_arg(remote):
    det, fake, _ = remote
    assert det.getTemperature(defs.runStatus.IDLE) == [40, 41]
    assert type(fake.seen_arg) is defs.runStatus


def test_remote_error_becomes_runtime_error(remote):
    det, *_ = remote

    with pytest.raises(RuntimeError, match="module 2 not responding"):
        det.getHostname()


def test_server_rejection_becomes_runtime_error(remote):
    det, *_ = remote

    with pytest.raises(RuntimeError, match="PermissionError"):
        det.fpath = "/etc"


@pytest.mark.parametrize("name", ["config", "hostname", "detsize"])
def test_not_settable_rejected_locally(remote, name):
    det, *_ = remote

    with pytest.raises(AttributeError):
        setattr(det, name, "x")


@pytest.mark.parametrize(
    "name",
    ["programFPGA", "config", "_secret", "__deepcopy__"],
)
def test_unknown_names_rejected_locally(remote, name):
    det, *_ = remote

    with pytest.raises(AttributeError):
        getattr(det, name)


# ---- against a controllable fake shim -----------------------------------


class FakeShim:
    """ROUTER that only answers when told to, optionally sending a stale reply first."""

    def __init__(self, ctx, addr):
        self.answer = threading.Event()
        self.stale_first = False
        self._stop = threading.Event()

        self._sock = ctx.socket(zmq.ROUTER)
        self._sock.bind(addr)

        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
        )
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            if not self._sock.poll(20):
                continue

            ident, raw = self._sock.recv_multipart()
            req = json.loads(raw)

            if not self.answer.is_set():
                continue  # silent: simulate a dead shim

            result = "pong" if req["op"] == "ping" else 0.1

            if self.stale_first:
                stale = {
                    "id": 999_999,
                    "ok": True,
                    "result": "stale",
                }
                self._sock.send_multipart(
                    [ident, json.dumps(stale).encode()]
                )

            rep = {
                "id": req["id"],
                "ok": True,
                "result": result,
            }
            self._sock.send_multipart(
                [ident, json.dumps(rep).encode()]
            )

    def close(self):
        self._stop.set()
        self._thread.join(2)
        self._sock.close(linger=0)


@pytest.fixture
def flaky():
    ctx = zmq.Context()
    addr = f"inproc://flaky-{uuid.uuid4().hex}"

    shim = FakeShim(ctx, addr)

    det = RemoteMythen3(
        addr,
        timeout=0.2,
        retry_interval=0.3,
        ping_timeout=0.1,
        ctx=ctx,
    )

    yield det, shim

    det.close()
    shim.close()
    ctx.term()


def test_timeout_then_fail_fast_then_recover(flaky):
    det, shim = flaky

    t0 = time.monotonic()

    with pytest.raises(TimeoutError):
        _ = det.exptime

    assert 0.15 < time.monotonic() - t0 < 1.0

    # Breaker open: fails at once, no network wait
    t0 = time.monotonic()

    with pytest.raises(ShimUnavailableError):
        _ = det.exptime

    assert time.monotonic() - t0 < 0.05

    # Shim comes back; after retry_interval a ping closes the breaker
    shim.answer.set()
    time.sleep(0.35)

    assert det.exptime == 0.1


def test_still_down_keeps_breaker_open(flaky):
    det, _ = flaky

    with pytest.raises(TimeoutError):
        _ = det.exptime

    time.sleep(0.35)  # ping allowed, but shim still silent

    with pytest.raises(ShimUnavailableError):
        _ = det.exptime

    t0 = time.monotonic()  # next one doesn't even ping

    with pytest.raises(ShimUnavailableError):
        _ = det.exptime

    assert time.monotonic() - t0 < 0.05


def test_stale_reply_ignored(flaky):
    det, shim = flaky

    shim.answer.set()
    shim.stale_first = True

    assert det.exptime == 0.1  # not "stale"
