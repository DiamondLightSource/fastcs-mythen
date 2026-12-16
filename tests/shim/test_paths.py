import os
from pathlib import Path

import pytest

from fastcs_mythen.shim.server import check_path, validate


@pytest.fixture
def dirs(tmp_path):
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"

    allowed.mkdir()
    outside.mkdir()

    (allowed / "link").symlink_to(outside)  # Symlink leading out

    prefixes = [Path(os.path.realpath(allowed))]  # As the shim command does

    return allowed, outside, prefixes


def test_path_inside_prefix_ok(dirs):
    allowed, _, prefixes = dirs

    check_path(str(allowed / "run1"), prefixes)  # Need not exist yet
    check_path(str(allowed / "a" / "b" / "file.h5"), prefixes)


def test_prefix_itself_ok(dirs):
    allowed, _, prefixes = dirs

    check_path(str(allowed), prefixes)


@pytest.mark.parametrize(
    "make_path",
    [
        lambda a, o: str(o / "file"),  # Plainly outside
        lambda a, o: str(a / ".." / "outside" / "file"),  # .. escape
        lambda a, o: str(a) + "-evil",  # Look-alike prefix
        lambda a, o: str(a / "link" / "file"),  # Symlink escape
        lambda a, o: "relative/path",  # Not absolute
        lambda a, o: "/etc/passwd",
    ],
    ids=["outside", "dotdot", "lookalike", "symlink", "relative", "etc"],
)
def test_bad_paths_rejected(dirs, make_path):
    allowed, outside, prefixes = dirs

    with pytest.raises(PermissionError):
        check_path(make_path(allowed, outside), prefixes)


@pytest.mark.parametrize("value", [None, 5, ["/tmp"]])
def test_non_string_rejected(dirs, value):
    *_, prefixes = dirs

    with pytest.raises(PermissionError):
        check_path(value, prefixes)


# ---- validate() ------------------------------------------------------------


@pytest.mark.parametrize(
    "req",
    [
        {"op": "ping"},
        {"op": "get", "name": "hostname"},
        {"op": "get", "name": "exptime"},
        {"op": "set", "name": "exptime", "value": 0.5},
        {"op": "set", "name": "fname", "value": "scan_001"},
        {"op": "call", "name": "rx_start", "args": []},
    ],
)
def test_allowed_requests(dirs, req):
    *_, prefixes = dirs

    validate(req, prefixes)


@pytest.mark.parametrize(
    "req",
    [
        {"op": "set", "name": "hostname", "value": "evil"},  # Read-only name
        {"op": "set", "name": "config", "value": "/x.cfg"},  # Never allowed
        {"op": "get", "name": "config"},
        {"op": "call", "name": "programFPGA", "args": []},  # Not on the list
        {"op": "call", "name": "exptime"},  # Wrong op for name
        {"op": "delete", "name": "exptime"},  # Unknown op
        {"op": "get"},  # No name
        {},  # Nothing
        {"op": "set", "name": "fname", "value": "../../x"},  # '/' in fname
    ],
)
def test_rejected_requests(dirs, req):
    *_, prefixes = dirs

    with pytest.raises(PermissionError):
        validate(req, prefixes)


def test_path_set_checked(dirs):
    allowed, outside, prefixes = dirs

    validate(
        {"op": "set", "name": "fpath", "value": str(allowed)},
        prefixes,
    )

    with pytest.raises(PermissionError):
        validate(
            {"op": "set", "name": "fpath", "value": str(outside)},
            prefixes,
        )

    with pytest.raises(PermissionError):
        validate(
            {"op": "set", "name": "badchannels", "value": "/etc/passwd"},
            prefixes,
        )


def test_reading_a_path_name_is_not_checked(dirs):
    *_, prefixes = dirs

    validate({"op": "get", "name": "fpath"}, prefixes)
