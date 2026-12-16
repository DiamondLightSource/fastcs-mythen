"""ZMQ shim that owns the slsdet Mythen3 object on the DAQ host.

This first part has no networking: it decides whether a request is allowed
(validate / check_path) and carries it out on the detector (execute).
"""

import json
import logging
import os
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import zmq

from fastcs_mythen.shim import allowlist, codec

log = logging.getLogger(__name__)


_LISTS = {
    "get": allowlist.GET_NAMES,
    "set": allowlist.SET_NAMES,
    "call": allowlist.CALL_NAMES,
}


def check_path(value: Any, prefixes: list[Path]) -> None:
    """Raise PermissionError unless value is an absolute path inside a prefix.

    prefixes must already be realpath'd (the shim command does that at startup).
    """
    if not isinstance(value, str) or not os.path.isabs(value):
        raise PermissionError(f"path must be absolute: {value!r}")

    real = Path(os.path.realpath(value))

    if not any(real.is_relative_to(p) for p in prefixes):
        raise PermissionError(f"path not under an allowed prefix: {value!r}")


def validate(req: dict, prefixes: list[Path]) -> None:
    """Raise PermissionError if the request must not reach slsdet."""
    op, name = req.get("op"), req.get("name")

    if op == "ping":
        return

    if op not in _LISTS or name not in _LISTS[op]:
        raise PermissionError(f"{op} {name!r} not allowed")

    if op == "set" and name in allowlist.PATH_NAMES:
        check_path(req.get("value"), prefixes)

    if op == "set" and name == "fname" and "/" in str(req.get("value")):
        raise PermissionError("fname must not contain '/'")


def execute(det: Any, req: dict) -> Any:
    """Carry out an already-validated request on the detector."""
    op, name = req["op"], req["name"]

    if op == "get":
        return getattr(det, name)

    if op == "set":
        setattr(det, name, codec.decode(req.get("value")))
        return None

    return getattr(det, name)(*codec.decode(req.get("args", [])))


def make_reply(
    req_id: Any,
    result: Any = None,
    error: BaseException | None = None,
) -> dict:
    """Build the JSON reply for a request."""
    if error is not None:
        return {
            "id": req_id,
            "ok": False,
            "error": f"{type(error).__name__}: {error}",
        }

    return {
        "id": req_id,
        "ok": True,
        "result": codec.encode(result),
    }


@dataclass
class _Job:
    """The one request the worker is currently running."""

    identity: bytes  # Which client to reply to
    req: dict
    timeout: float
    deadline: float


class ShimServer:
    def __init__(
        self,
        det: Any,
        bind: str,
        prefixes: list[Path],
        timeout: float = 5.0,
        start_timeout: float = 30.0,
        hang_limit: float = 60.0,
        ctx: zmq.Context | None = None,
    ):
        self.det = det
        self.bind = bind
        self.prefixes = prefixes
        self.timeout = timeout
        self.start_timeout = start_timeout
        self.hang_limit = hang_limit
        self.ctx = ctx or zmq.Context.instance()

        self.ready = threading.Event()  # Set once sockets are bound
        self._results_addr = f"inproc://shim-results-{id(self)}"
        self._jobs: queue.Queue[dict | None] = queue.Queue()

    # ---- worker thread: the ONLY place slsdet is touched ----------------

    def _worker(self) -> None:
        out = self.ctx.socket(zmq.PAIR)
        out.connect(self._results_addr)

        while (req := self._jobs.get()) is not None:
            try:
                rep = make_reply(req.get("id"), execute(self.det, req))
            except Exception as e:  # slsdet error OR result that can't be encoded
                rep = make_reply(req.get("id"), error=e)

            out.send_json(rep)

        out.close(linger=0)

    @staticmethod
    def _send(router: zmq.Socket, identity: bytes, rep: dict) -> None:
        router.send_multipart([identity, json.dumps(rep).encode()])

    # ---- main thread: sockets, validation, timeouts ----------------------

    def serve_forever(self, stop: threading.Event | None = None) -> None:
        stop = stop or threading.Event()

        router = self.ctx.socket(zmq.ROUTER)
        router.bind(self.bind)

        results = self.ctx.socket(zmq.PAIR)
        results.bind(self._results_addr)  # Bind before the worker connects

        threading.Thread(
            target=self._worker,
            name="slsdet-worker",
            daemon=True,
        ).start()

        poller = zmq.Poller()
        poller.register(router, zmq.POLLIN)
        poller.register(results, zmq.POLLIN)

        pending: deque[tuple[bytes, dict]] = deque()
        inflight: _Job | None = None
        hung_since: float | None = None

        log.info("shim ready on %s", self.bind)
        self.ready.set()

        try:
            while not stop.is_set():
                events = dict(poller.poll(50))
                now = time.monotonic()

                # 1. A new request arrived
                if router in events:
                    frames = router.recv_multipart()
                    identity, raw = frames[0], frames[-1]
                    req_id = None

                    try:
                        req = json.loads(raw)

                        if not isinstance(req, dict):
                            raise ValueError("request must be a JSON object")

                        req_id = req.get("id")
                        validate(req, self.prefixes)

                    except Exception as e:
                        log.warning("rejected %r: %s", raw[:200], e)
                        self._send(
                            router,
                            identity,
                            make_reply(req_id, error=e),
                        )

                    else:
                        if req.get("op") == "ping":
                            if hung_since is None:
                                rep = make_reply(req_id, "pong")
                            else:
                                rep = make_reply(
                                    req_id,
                                    error=RuntimeError("shim hung"),
                                )

                            self._send(router, identity, rep)

                        elif hung_since is not None and inflight is not None:
                            err = RuntimeError(
                                f"shim busy/hung on {inflight.req.get('name')} "
                                f"for {now - hung_since:.0f} s"
                            )

                            self._send(
                                router,
                                identity,
                                make_reply(req_id, error=err),
                            )

                        else:
                            pending.append((identity, req))

                # 2. The worker finished a request
                if results in events:
                    rep = results.recv_json()

                    if inflight is not None and hung_since is None:
                        self._send(router, inflight.identity, rep)

                    elif inflight is not None and hung_since is not None:
                        log.warning(
                            "stuck %s %s returned after %.0f s; healthy again",
                            inflight.req.get("op"),
                            inflight.req.get("name"),
                            now - hung_since,
                        )

                        hung_since = None  # Late result is discarded

                    inflight = None

                # 3. The current request overran its timeout
                if (
                    inflight is not None
                    and hung_since is None
                    and now > inflight.deadline
                ):
                    op = inflight.req.get("op")
                    name = inflight.req.get("name")

                    log.error(
                        "%s %s timed out after %.1f s",
                        op,
                        name,
                        inflight.timeout,
                    )

                    err = TimeoutError(
                        f"{op} {name} took longer than {inflight.timeout} s"
                    )

                    self._send(
                        router,
                        inflight.identity,
                        make_reply(inflight.req.get("id"), error=err),
                    )

                    hung_since = now

                    # Anything queued behind it would only wait: fail it now
                    while pending:
                        identity, req = pending.popleft()
                        busy = RuntimeError(f"shim busy/hung on {name}")

                        self._send(
                            router,
                            identity,
                            make_reply(req.get("id"), error=busy),
                        )

                # 4. Stuck for too long: let the supervisor restart us
                if (
                    hung_since is not None
                    and now - hung_since > self.hang_limit
                ):
                    log.critical(
                        "slsdet call stuck for %.0f s, exiting",
                        now - hung_since,
                    )

                    os._exit(1)

                # 5. Worker free: start the next request
                if inflight is None and pending:
                    identity, req = pending.popleft()

                    t = (
                        self.start_timeout
                        if req.get("name") in allowlist.SLOW_CALLS
                        else self.timeout
                    )

                    inflight = _Job(identity, req, t, now + t)

                    log.debug(
                        "%s %s %s",
                        req["op"],
                        req["name"],
                        req.get("value", req.get("args", "")),
                    )

                    self._jobs.put(req)

        finally:
            self._jobs.put(None)  # Tell the worker to finish
            router.close(linger=0)
            results.close(linger=0)
