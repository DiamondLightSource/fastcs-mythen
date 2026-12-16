from slsdet import defs

from fastcs_mythen.shim.server import execute


class FakeDet:
    def __init__(self):
        self.exptime = 0.1
        self.timing = defs.timingMode.AUTO_TIMING
        self.seen_arg = None

    def getTemperature(self, idx):
        self.seen_arg = idx
        return [41, 42]


def test_get():
    assert execute(FakeDet(), {"op": "get", "name": "exptime"}) == 0.1


def test_set_decodes_enum():
    det = FakeDet()

    wire = {
        "__enum__": "timingMode",
        "value": int(defs.timingMode.TRIGGER_EXPOSURE.value),
    }

    assert execute(det, {"op": "set", "name": "timing", "value": wire}) is None
    assert det.timing == defs.timingMode.TRIGGER_EXPOSURE
    assert type(det.timing) is defs.timingMode


def test_call_decodes_args():
    det = FakeDet()

    idx = defs.runStatus.IDLE  # Any enum will do; the fake just records it

    wire = [
        {
            "__enum__": "runStatus",
            "value": int(idx.value),
        }
    ]

    assert execute(
        det,
        {"op": "call", "name": "getTemperature", "args": wire},
    ) == [41, 42]

    assert det.seen_arg == idx and type(det.seen_arg) is type(idx)
