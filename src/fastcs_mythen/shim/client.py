"""
Client side of the shim: a stand-in for slsdet.Mythen3.

Attribute reads, attribute writes and method calls on RemoteMythen3 are sent
to the shim as get / set / call requests. Only names in the allowlist work.
"""

import itertools
import logging
import time
from typing import Any

import zmq

from fastcs_mythen.shim import allowlist, codec

log = logging.getLogger(__name__)


class ShimUnavailableError(RuntimeError):
    """Raised at once, with no network wait, while the shim is known to be down."""


class RemoteMythen3:
    def __init__(
        self,
        address: str,
        timeout: float = 1.0,
        start_timeout: float = 30.0,
        retry_interval: float = 2.0,
        ping_timeout: float = 0.2,
        ctx: zmq.Context | None = None,
    ):
        # Internal fields bypass our own __setattr__ (which would send them to the shim)
        self._init("_address", address)
        self._init("_timeout", timeout)
        self._init("_start_timeout", start_timeout)
        self._init("_retry_interval", retry_interval)
        self._init("_ping_timeout", ping_timeout)
        self._init("_ctx", ctx or zmq.Context.instance())
        self._init("_ids", itertools.count(1))
        self._init("_open", False)  # circuit breaker state
        self._init("_next_ping", 0.0)
        self._connect()

    # ---- plumbing ---------------------------------------------------------

    def _init(self, name: str, value: Any) -> None:
        object.__setattr__(self, name, value)

    def _connect(self) -> None:
        sock = self._ctx.socket(zmq.DEALER)
        sock.setsockopt(zmq.LINGER, 0)
        sock.connect(self._address)
        self._init("_sock", sock)

    def close(self) -> None:
        self._sock.close()

    def _send_recv(self, req: dict, timeout: float) -> dict:
        req = {**req, "id": next(self._ids)}
        self._sock.send_json(req)
        deadline = time.monotonic() + timeout

        while (left := deadline - time.monotonic()) > 0:
            if self._sock.poll(max(1, int(left * 1000))):
                rep = self._sock.recv_json()

                if isinstance(rep, dict) and rep.get("id") == req["id"]:
                    return rep

                # Otherwise a late reply to an earlier, timed-out request: drop it

        # New socket: throws away anything still queued for a dead shim
        self._sock.close()
        self._connect()

        raise TimeoutError(
            f"{req['op']} {req.get('name')} timed out after {timeout} s"
        )

    # ---- circuit breaker --------------------------------------------------

    def _try_close_breaker(self) -> None:
        now = time.monotonic()

        if now < self._next_ping:
            raise ShimUnavailableError(f"shim at {self._address} unavailable")

        try:
            ok = bool(
                self._send_recv(
                    {"op": "ping"}, self._ping_timeout
                ).get("ok")
            )
        except TimeoutError:
            ok = False

        if not ok:
            # No answer, or the shim answered "hung"
            self._init("_next_ping", now + self._retry_interval)
            raise ShimUnavailableError(f"shim at {self._address} unavailable")

        self._init("_open", False)
        log.info("shim at %s reconnected", self._address)

    def _request(
        self,
        op: str,
        name: str,
        *,
        args: Any = None,
        value: Any = None,
        timeout: float | None = None,
    ) -> Any:
        if self._open:
            self._try_close_breaker()  # raises ShimUnavailableError if still down

        req: dict[str, Any] = {"op": op, "name": name}

        if op == "call":
            req["args"] = codec.encode(list(args or ()))

        if op == "set":
            req["value"] = codec.encode(value)

        try:
            rep = self._send_recv(req, timeout or self._timeout)

        except TimeoutError:
            self._init("_open", True)
            self._init(
                "_next_ping",
                time.monotonic() + self._retry_interval,
            )
            log.warning(
                "shim at %s not responding; failing fast until it is back",
                self._address,
            )
            raise

        if not rep.get("ok"):
            raise RuntimeError(rep.get("error", "unknown shim error"))

        return codec.decode(rep.get("result"))

    # ---- the Mythen3-like surface ----------------------------------------

    def __getattr__(self, name: str) -> Any:
        # Only called when normal lookup fails, so _sock, close() etc.
        # never get here
        if name.startswith("_"):
            raise AttributeError(name)

        if name in allowlist.CALL_NAMES:
            t = (
                self._start_timeout
                if name in allowlist.SLOW_CALLS
                else self._timeout
            )
            return lambda *args: self._request(
                "call",
                name,
                args=args,
                timeout=t,
            )

        if name in allowlist.GET_NAMES:
            return self._request("get", name)

        raise AttributeError(
            f"{name!r} is not available through the shim"
        )

    def __setattr__(self, name: str, value: Any) -> None:
        if name not in allowlist.SET_NAMES:
            raise AttributeError(
                f"{name!r} cannot be set through the shim"
            )

        self._request("set", name, value=value)
