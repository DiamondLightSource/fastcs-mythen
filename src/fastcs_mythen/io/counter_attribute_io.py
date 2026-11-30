from dataclasses import KW_ONLY, dataclass
from typing import Any

from fastcs.attributes import AttributeIO, AttributeIORef, AttrR, AttrW
from fastcs.datatypes import DType_T
from slsdet import Mythen3


@dataclass
class CounterEnabledAttributeIORef(AttributeIORef):
    counter_index: int
    _: KW_ONLY
    update_period: float | None = 1.0


class CounterEnabledAttributeIO(AttributeIO[DType_T, CounterEnabledAttributeIORef]):
    def __init__(self, detector: Mythen3):
        self.detector = detector
        super().__init__()

    def _get_enabled_mask(self) -> int:
        return int(self.detector.getCounterMask()[0])

    async def update(self, attr: AttrR[DType_T, CounterEnabledAttributeIORef]):
        try:
            bit = 1 << attr.io_ref.counter_index
            await attr.update(bool(self._get_enabled_mask() & bit))
        except Exception as e:
            print(f"Error reading counter {attr.io_ref.counter_index} enabled: {e}")

    async def send(
        self, attr: AttrW[DType_T, CounterEnabledAttributeIORef], value: Any
    ):
        try:
            bit = 1 << attr.io_ref.counter_index
            mask = self._get_enabled_mask()
            self.detector.setCounterMask(mask | bit if value else mask & ~bit)
        except Exception as e:
            print(
                f"Error setting counter {attr.io_ref.counter_index} enabled state to {value}: {e}"
            )
