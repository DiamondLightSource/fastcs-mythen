"""ZMQ shim that owns the slsdet Mythen3 object on the DAQ host.

This first part has no networking: it decides whether a request is allowed
(validate / check_path) and carries it out on the detector (execute).
"""

import os
from pathlib import Path
from typing import Any

from fastcs_mythen.shim import allowlist, codec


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
