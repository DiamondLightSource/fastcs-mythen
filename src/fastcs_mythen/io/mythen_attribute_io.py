from dataclasses import KW_ONLY, dataclass
from typing import Any

from fastcs.attributes import AttributeIO, AttributeIORef, AttrR, AttrW
from fastcs.datatypes import DType_T
from slsdet import Mythen3

# logger = bind_logger(__name__)


@dataclass
class MythenAttributeIORef(AttributeIORef):
    command_name: str
    _: KW_ONLY
    update_period: float | None = 0.2


class MythenAttributeIO(AttributeIO[DType_T, MythenAttributeIORef]):
    def __init__(self, detector: Mythen3):
        self.detector = detector
        super().__init__()

    async def update(self, attr: AttrR[DType_T, MythenAttributeIORef]):
        value = getattr(self.detector, attr.io_ref.command_name)
        # Messy that this is here, address later
        if attr.io_ref.command_name == "rx_framescaught" and isinstance(value, list):
            initial_value = value
            value = min(initial_value)
            if isinstance(value, list):
                value = int(value[0])
        try:
            await attr.update(value)
        except Exception as e:
            print(f"Error updating {attr.io_ref.command_name} to {value}: {e}")

    async def send(self, attr: AttrW[DType_T, MythenAttributeIORef], value: Any):
        try:
            setattr(self.detector, attr.io_ref.command_name, value)
        except Exception as e:
            print(f"Error sending {value} to {attr.io_ref.command_name}: {e}")
