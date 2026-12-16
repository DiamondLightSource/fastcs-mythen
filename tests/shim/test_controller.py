import asyncio

import pytest
from slsdet import defs

from fastcs_mythen.controllers.mythen_controller import MythenController


class FakeDetector:
    def __init__(self, statuses=None, fwrite=True, fail=None):
        self._statuses = list(statuses or [[defs.runStatus.IDLE]])
        self.fwrite = fwrite
        self.findex = 4
        self.rx_stopped = False
        self._fail = fail

    def getDetectorStatus(self):
        if self._fail:
            raise self._fail

        # Return the next status list; keep returning the last one
        return (
            self._statuses.pop(0)
            if len(self._statuses) > 1
            else self._statuses[0]
        )

    def rx_stop(self):
        self.rx_stopped = True


def run(coro):
    return asyncio.run(coro)


def test_finish_acquisition_normal():
    det = FakeDetector(
        statuses=[
            [defs.runStatus.RUNNING],
            [defs.runStatus.IDLE],
        ]
    )

    run(MythenController(det)._finish_acquisition())

    assert det.rx_stopped
    assert det.findex == 5


def test_finish_acquisition_no_file_write():
    det = FakeDetector(fwrite=False)

    run(MythenController(det)._finish_acquisition())

    assert det.rx_stopped
    assert det.findex == 4   # findex is only bumped when fwrite is on


def test_finish_acquisition_survives_shim_loss(capsys):
    det = FakeDetector(
        fail=RuntimeError("shim unavailable")
    )

    run(MythenController(det)._finish_acquisition())  # must not raise

    assert "did not finish cleanly" in capsys.readouterr().out
    assert not det.rx_stopped


def test_finish_acquisition_can_still_be_cancelled():
    det = FakeDetector(
        statuses=[[defs.runStatus.RUNNING]]  # never finishes
    )

    async def go():
        task = asyncio.create_task(
            MythenController(det)._finish_acquisition()
        )

        await asyncio.sleep(0.1)
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

    run(go())
