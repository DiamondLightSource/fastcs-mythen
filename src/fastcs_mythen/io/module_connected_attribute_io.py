from dataclasses import KW_ONLY, dataclass

from fastcs.attributes import AttributeIO, AttributeIORef, AttrR
from fastcs.datatypes import DType_T
from slsdet import Mythen3


@dataclass
class ModuleConnectedAttributeIORef(AttributeIORef):
    module_index: int
    _: KW_ONLY
    update_period: float | None = 1.0


class ModuleConnectedAttributeIO(AttributeIO[DType_T, ModuleConnectedAttributeIORef]):
    def __init__(self, detector: Mythen3):
        self.detector = detector
        super().__init__()

    async def update(self, attr: AttrR[DType_T, ModuleConnectedAttributeIORef]):
        # Ask only this module's detector server, so one dead module
        # doesn't hide the state of the others
        try:
            self.detector.getDetectorStatus([attr.io_ref.module_index])
            connected = True
        except Exception as e:
            print(f"Module {attr.io_ref.module_index + 1} not responding: {e}")
            connected = False
        await attr.update(connected)
