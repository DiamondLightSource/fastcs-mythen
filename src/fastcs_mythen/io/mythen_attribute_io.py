from collections.abc import Callable
from dataclasses import KW_ONLY, dataclass
from typing import Any

from fastcs.attributes import AttributeIO, AttributeIORef, AttrR, AttrW
from fastcs.datatypes import DType_T
from slsdet import Mythen3


@dataclass
class MythenAttributeIORef(AttributeIORef):
    command_name: str
    _: KW_ONLY
    reduce: Callable[[Any], Any] | None = None
    update_period: float | None = 0.2


class MythenAttributeIO(AttributeIO[DType_T, MythenAttributeIORef]):
    def __init__(self, detector: Mythen3):
        self.detector = detector
        super().__init__()

    async def update(self, attr: AttrR[DType_T, MythenAttributeIORef]):
        try:
            value = getattr(self.detector, attr.io_ref.command_name)
            if attr.io_ref.reduce is not None:
                value = attr.io_ref.reduce(value)
            await attr.update(value)
        except Exception as e:
            print(f"Error updating {attr.io_ref.command_name}: {e}")

    async def send(self, attr: AttrW[DType_T, MythenAttributeIORef], value: Any):
        if attr.io_ref.command_name == "badchannels" and str(value).strip().lower() in [
            "none",
            "0",
        ]:
            print(f"Refusing to set badchannels to {value}, clear bad channels in CLI")
            return
        try:
            setattr(self.detector, attr.io_ref.command_name, value)
            if attr.io_ref.command_name == "badchannels" and isinstance(attr, AttrR):
                await attr.update(value)
        except Exception as e:
            print(f"Error sending {value} to {attr.io_ref.command_name}: {e}")
