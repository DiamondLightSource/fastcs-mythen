from fastcs.attributes import AttrR, AttrW

from fastcs_mythen.controllers.mythen_controller import MythenController
from fastcs_mythen.shim import allowlist


def _names(kind):
    for v in vars(MythenController).values():
        if isinstance(v, kind) and v.has_io_ref():
            if n := getattr(v.io_ref, "command_name", None):
                yield n


def test_every_read_attribute_is_gettable():
    assert set(_names(AttrR)) <= allowlist.GET_NAMES


def test_every_write_attribute_is_settable():
    assert set(_names(AttrW)) <= allowlist.SET_NAMES


def test_config_is_never_allowed():
    for names in (allowlist.GET_NAMES, allowlist.SET_NAMES, allowlist.CALL_NAMES):
        assert "config" not in names
