import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
import zmq
from slsdet import defs

from fastcs_mythen.shim.server import ShimServer


class FakeMythen3:
    def __init__(self):
        self.exptime = 0.1
        self.status = defs.runStatus.IDLE
        self.fpath = Path("/tmp")    # real slsdet returns a pathlib.Path
        self.release = threading.Event()  # lets a test end the "stuck" start()

    def getTemperature(self, idx):
        return [40, 41]

    def getModuleId(self):
        return np.array([7, 8])

    def getHostname(self):
        raise RuntimeError("module 2 not responding")

    def start(self):
        self.release.wait(5)  # pretend slsdet is stuck


@pytest.fixture
def shim(tmp_path):
    ctx = zmq.Context()
    fake = FakeMythen3()
    addr = f"inproc://shim-test-{uuid.uuid4().hex}"

    server = ShimServer(
        fake,
        addr,
        [Path(os.path.realpath(tmp_path))],
        timeout=0.2,
        start_timeout=0.2,
        hang_limit=60,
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

    dealer = ctx.socket(zmq.DEALER)
    dealer.setsockopt(zmq.LINGER, 0)
    dealer.connect(addr)

    ids = iter(range(1, 10_000))

    def ask(req: dict[str, Any], timeout: float = 2.0) -> dict[str, Any]:
        req = {"id": next(ids), **req}
        dealer.send_json(req)

        assert dealer.poll(int(timeout * 1000)), f"no reply to {req}"

        rep = cast(dict[str, Any], dealer.recv_json())

        assert rep["id"] == req["id"]

        return rep

    yield fake, ask, dealer, tmp_path

    fake.release.set()
    stop.set()
    thread.join(2)
    dealer.close()
    ctx.term()


def test_get(shim):
    _, ask, *_ = shim

    assert ask({"op": "get", "name": "exptime"}) == {
        "id": 1,
        "ok": True,
        "result": 0.1,
    }


def test_set_then_get(shim):
    fake, ask, *_ = shim

    assert ask({"op": "set", "name": "exptime", "value": 0.5})["ok"]
    assert fake.exptime == 0.5
    assert ask({"op": "get", "name": "exptime"})["result"] == 0.5


def test_enum_result_is_encoded(shim):
    _, ask, *_ = shim

    rep = ask({"op": "get", "name": "status"})

    assert rep["result"] == {
        "__enum__": "runStatus",
        "value": 0,
    }


def test_call_with_enum_arg(shim):
    _, ask, *_ = shim

    arg = {"__enum__": "runStatus", "value": 0}

    assert ask(
        {
            "op": "call",
            "name": "getTemperature",
            "args": [arg],
        }
    )["result"] == [40, 41]


def test_numpy_result(shim):
    _, ask, *_ = shim

    assert ask(
        {
            "op": "call",
            "name": "getModuleId",
            "args": [],
        }
    )["result"] == [7, 8]


def test_rejected_name(shim):
    _, ask, *_ = shim

    rep = ask(
        {
            "op": "set",
            "name": "hostname",
            "value": "evil",
        }
    )

    assert not rep["ok"] and rep["error"].startswith("PermissionError")


def test_rejected_path(shim):
    _, ask, _, tmp_path = shim

    assert ask(
        {
            "op": "set",
            "name": "fpath",
            "value": str(tmp_path / "ok"),
        }
    )["ok"]

    rep = ask(
        {
            "op": "set",
            "name": "fpath",
            "value": "/etc",
        }
    )

    assert not rep["ok"] and "PermissionError" in rep["error"]


def test_bad_json(shim):
    _, _, dealer, _ = shim

    dealer.send(b"not json")

    assert dealer.poll(2000)

    rep = dealer.recv_json()

    assert rep["id"] is None and not rep["ok"]


def test_remote_exception_is_reported(shim):
    _, ask, *_ = shim

    rep = ask(
        {
            "op": "call",
            "name": "getHostname",
            "args": [],
        }
    )

    assert rep == {
        "id": 1,
        "ok": False,
        "error": "RuntimeError: module 2 not responding",
    }


def test_ping(shim):
    _, ask, *_ = shim

    assert ask({"op": "ping"})["result"] == "pong"


def test_timeout_then_hung_then_recovery(shim):
    fake, ask, *_ = shim

    # start() blocks longer than start_timeout (0.2 s)
    rep = ask(
        {
            "op": "call",
            "name": "start",
            "args": [],
        }
    )

    assert not rep["ok"] and rep["error"].startswith("TimeoutError")

    # While hung: immediate errors, nothing queues behind the stuck call
    t0 = time.monotonic()

    rep = ask({"op": "get", "name": "exptime"})

    assert not rep["ok"] and "busy/hung" in rep["error"]
    assert time.monotonic() - t0 < 0.5
    assert not ask({"op": "ping"})["ok"]

    # The stuck call returns: the shim becomes healthy again
    fake.release.set()

    deadline = time.monotonic() + 2

    while not ask({"op": "ping"})["ok"]:
        assert time.monotonic() < deadline, "shim never recovered"
        time.sleep(0.05)

    assert ask({"op": "get", "name": "exptime"})["result"] == 0.1
