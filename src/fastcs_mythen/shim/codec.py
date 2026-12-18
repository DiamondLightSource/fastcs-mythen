"""JSON wire encoding for values passed between RemoteMythen3 and the shim.

slsdet returns types JSON can't carry (pybind11 enums, Geometry namedtuples,
numpy scalars/arrays). encode() turns them into JSON-safe values with tags;
decode() turns the tags back into the real slsdet types on the other side.
"""

from datetime import timedelta
from pathlib import PurePath
from typing import Any

import numpy as np
from slsdet import defs
from slsdet.utils import Geometry


def _defs_enum_type(name: str) -> Any:
    """Return the slsdet enum class called `name`, refusing anything else."""
    t = getattr(defs, name, None)
    if t is None or not hasattr(t, "__members__"):
        raise TypeError(f"not a slsdet enum: {name!r}")
    return t


def _is_defs_enum(obj: Any) -> bool:
    """True if obj is a member of one of slsdet's defs enums."""
    t = type(obj)
    return getattr(defs, t.__name__, None) is t


def encode(obj: Any) -> Any:
    """Convert a Python/slsdet value into something json.dumps accepts."""
    if _is_defs_enum(obj):  # First: covers enums even if they were int subclasses
        return {"__enum__": type(obj).__name__, "value": int(obj.value)}

    if obj is None or isinstance(obj, (bool, str)):  # bool before int
        return obj

    if isinstance(obj, np.generic):  # np.int64, np.float64, np.bool_ ...
        return obj.item()

    if isinstance(obj, (int, float)):
        return obj

    if isinstance(obj, Geometry):  # Before tuple: Geometry IS a tuple
        return {"__geo__": [encode(obj.x), encode(obj.y)]}

    if isinstance(obj, timedelta):
        return {"__timedelta__": obj.total_seconds()}

    if isinstance(obj, PurePath):  # slsdet returns fpath/settingspath as Path
        return str(obj)

    if isinstance(obj, np.ndarray):
        return encode(obj.tolist())

    if isinstance(obj, (list, tuple)):
        return [encode(x) for x in obj]

    raise TypeError(f"cannot encode {type(obj).__name__}")


def decode(obj: Any) -> Any:
    """Reverse encode(): rebuild slsdet enums, Geometry and timedelta."""
    if isinstance(obj, list):
        return [decode(x) for x in obj]

    if isinstance(obj, dict):
        if "__enum__" in obj:
            return _defs_enum_type(obj["__enum__"])(obj["value"])

        if "__geo__" in obj:
            return Geometry(*obj["__geo__"])

        if "__timedelta__" in obj:
            return timedelta(seconds=obj["__timedelta__"])

        raise TypeError(f"unknown tagged value {obj!r}")

    return obj
