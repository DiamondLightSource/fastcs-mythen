import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest
from slsdet import defs
from slsdet.utils import Geometry

from fastcs_mythen.shim.codec import decode, encode


def roundtrip(value):
    # Through real JSON text, exactly like the wire
    return decode(json.loads(json.dumps(encode(value))))


@pytest.mark.parametrize(
    "value",
    [
        defs.runStatus.RUNNING,
        defs.timingMode.TRIGGER_EXPOSURE,
        defs.fileFormat.HDF5,
    ],
)
def test_enum_roundtrip_gives_real_defs_member(value):
    out = roundtrip(value)
    assert out == value
    assert type(out) is type(value)


def test_enum_wire_form():
    assert encode(defs.runStatus.IDLE) == {
        "__enum__": "runStatus",
        "value": 0,
    }


def test_list_of_enums():
    # getDetectorStatus() / getTemperatureList() return lists of enums
    value = [defs.runStatus.IDLE, defs.runStatus.RUNNING]
    out = roundtrip(value)

    assert out == value
    assert all(type(o) is type(v) for o, v in zip(out, value, strict=True))


def test_geometry_roundtrip_keeps_x_and_y():
    out = roundtrip(Geometry(x=1280, y=1))

    assert isinstance(out, Geometry)
    assert (out.x, out.y) == (1280, 1)
    assert (out[0], out[1]) == (1280, 1)  # connect() indexes module_size


def test_list_of_geometry():
    out = roundtrip([Geometry(1, 2), Geometry(3, 4)])

    assert out == [Geometry(1, 2), Geometry(3, 4)]


def test_timedelta_roundtrip():
    out = roundtrip(timedelta(milliseconds=150))

    assert out == timedelta(milliseconds=150)


@pytest.mark.parametrize(
    "value, expected",
    [
        (np.int64(5), 5),
        (np.float64(0.5), 0.5),
        (np.bool_(True), True),
        (np.array([1, 2, 3], dtype=np.uint32), [1, 2, 3]),
    ],
)
def test_numpy_becomes_plain_python(value, expected):
    out = roundtrip(value)

    assert out == expected
    assert type(out) is type(expected)


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        0,
        -3,
        1.5,
        "abc",
        [],
        [1, [2, 3]],
        [[0, 5], [1279]],
    ],
)
def test_plain_values_unchanged(value):
    assert roundtrip(value) == value


def test_bool_stays_bool():
    assert roundtrip(True) is True


def test_path_encodes_as_plain_string():
    assert encode(Path("/tmp/shimtest")) == "/tmp/shimtest"
    assert decode(encode(Path("/tmp"))) == "/tmp"


def test_unknown_type_rejected():
    with pytest.raises(TypeError):
        encode(object())


def test_decode_rejects_non_enum_defs_attribute():
    # Only real enum types may be built from the wire
    with pytest.raises(TypeError):
        decode({"__enum__": "no_such_thing", "value": 0})


def test_decode_rejects_unknown_tag():
    with pytest.raises(TypeError):
        decode({"__weird__": 1})
