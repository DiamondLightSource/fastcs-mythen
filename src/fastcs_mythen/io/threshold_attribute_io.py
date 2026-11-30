from dataclasses import KW_ONLY, dataclass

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

    # TODO: Need a check to see if all the values are the same else it returns a list

    async def update(self, attr: AttrR[DType_T, ThresholdAttributeIORef]):
        if isinstance(self.detector.counters, list):
            thresholds = self.detector.threshold

    #     threshold = self.detector.threshold(attr.io_ref.counter_index)
    #     await attr.update(threshold)

    # async def send(self, attr: AttrW[DType_T, ThresholdAttributeIORef], value=Any):
    #     self.detector.threshold(attr.io_ref.counter_index, attr.value)
