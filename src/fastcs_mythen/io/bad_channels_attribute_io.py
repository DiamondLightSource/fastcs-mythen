from dataclasses import KW_ONLY, dataclass
from typing import Any

from fastcs.attributes import AttributeIO, AttributeIORef, AttrR, AttrW
from fastcs.datatypes import DType_T
from slsdet import Mythen3

# slsdet treats these as "unset all bad channels"
CLEAR_VALUES = ["none", "0"]


@dataclass
class BadChannelsAttributeIORef(AttributeIORef):
    _: KW_ONLY
    update_period: float | None = None


class BadChannelsAttributeIO(AttributeIO[DType_T, BadChannelsAttributeIORef]):
    """IO for the bad channels mask.

    send: applies a bad channels file to the detector. The detector only stores the
    channel numbers, not the path, so the readback is set here on success.

    update: reads the masked channels from the detector as detector-wide numbers.
    """

    def __init__(self, detector: Mythen3, channels_per_module: int):
        self.detector = detector
        self.channels_per_module = channels_per_module
        super().__init__()

    def _flatten(self, value: Any) -> Any:
        # slsdet returns one list per module, numbered within each module.
        # Convert to detector-wide numbers: module_index * channels_per_module + ch
        if isinstance(value, list) and value and isinstance(value[0], list):
            return [
                module * self.channels_per_module + channel
                for module, channels in enumerate(value)
                for channel in channels
            ]
        return value

    async def update(self, attr: AttrR[DType_T, BadChannelsAttributeIORef]):
        try:
            await attr.update(self._flatten(self.detector.badchannels))
        except Exception as e:
            print(f"Error updating bad channels: {e}")

    async def send(self, attr: AttrW[DType_T, BadChannelsAttributeIORef], value: Any):
        if str(value).strip().lower() in CLEAR_VALUES:
            print(f"Refusing to set badchannels to {value}, clear bad channels in CLI")
            return
        try:
            self.detector.badchannels = value
            # Only reached if the detector accepted the file, so the readback
            # always shows the last path that was actually applied
            if isinstance(attr, AttrR):
                await attr.update(value)
        except Exception as e:
            print(f"Error setting bad channels file {value}: {e}")
