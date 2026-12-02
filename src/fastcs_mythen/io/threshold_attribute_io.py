from dataclasses import KW_ONLY, dataclass
from typing import Any

from fastcs.attributes import AttributeIO, AttributeIORef, AttrR, AttrW
from fastcs.datatypes import DType_T
from slsdet import Mythen3


@dataclass
class ThresholdAttributeIORef(AttributeIORef):
    counter_index: int
    _: KW_ONLY
    update_period: float | None = 1.0


class ThresholdAttributeIO(AttributeIO[DType_T, ThresholdAttributeIORef]):
    def __init__(self, detector: Mythen3):
        self.detector = detector
        super().__init__()

    def _get_energies(self) -> list[int]:
        energies = self.detector.getAllThresholdEnergy()
        return list(energies[0])

    async def update(self, attr: AttrR[DType_T, ThresholdAttributeIORef]):
        try:
            energies = self._get_energies()
            await attr.update(int(energies[attr.io_ref.counter_index]))
        except Exception as e:
            print(f"Error reading threshold {attr.io_ref.counter_index}: {e}")

    async def send(self, attr: AttrW[DType_T, ThresholdAttributeIORef], value: Any):
        try:
            energies = self._get_energies()
            energies[attr.io_ref.counter_index] = int(value)
            self.detector.threshold = energies
        except Exception as e:
            print(
                f"Error setting threshold {attr.io_ref.counter_index} to {value}: {e}"
            )
