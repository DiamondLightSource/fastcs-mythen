import asyncio
import enum
from typing import Any

import numpy as np
from bidict import bidict
from fastcs.attributes import AttrR, AttrRW
from fastcs.controllers.controller import Controller
from fastcs.datatypes import Bool, Enum, Float, Int, String, Waveform
from fastcs.methods import command
from slsdet import defs

from fastcs_mythen.io.bad_channels_attribute_io import (
    BadChannelsAttributeIO,
    BadChannelsAttributeIORef,
)
from fastcs_mythen.io.counter_attribute_io import (
    CounterEnabledAttributeIO,
    CounterEnabledAttributeIORef,
)
from fastcs_mythen.io.enum_attribute_io import EnumAttributeIO, EnumAttributeIORef
from fastcs_mythen.io.module_connected_attribute_io import (
    ModuleConnectedAttributeIO,
    ModuleConnectedAttributeIORef,
)
from fastcs_mythen.io.mythen_attribute_io import (
    MythenAttributeIO,
    MythenAttributeIORef,
)
from fastcs_mythen.io.temperature_attribute_io import (
    TemperatureAttributeIO,
    TemperatureAttributeIORef,
)
from fastcs_mythen.io.threshold_attribute_io import (
    ThresholdAttributeIO,
    ThresholdAttributeIORef,
)

TimingMode: enum.IntEnum = defs.timingMode
RunStatus: enum.IntEnum = defs.runStatus

CHANNELS_PER_MODULE = 1280
MAX_MODULES = 28
MAX_BAD_CHANNELS = CHANNELS_PER_MODULE * MAX_MODULES


class TriggerMode(enum.StrEnum):
    Auto = "Auto Timing"
    Trigger = "Trigger Exposure"
    Gating = "Gating"
    Trigger_Gating = "Trigger Gating"


class DetectorStatus(enum.StrEnum):
    Idle = "Idle"
    Error = "Error"
    Waiting = "Waiting"
    RunFinished = "Run Finished"
    Transmitting = "Transmitting"
    Running = "Running"
    Stopped = "Stopped"


class FileFormat(enum.StrEnum):
    Binary = "Binary"
    HDF5 = "HDF5"


class BitDepth(enum.IntEnum):
    BitDepth8 = 8
    BitDepth16 = 16
    BitDepth32 = 32


TRIGGER_MODE_ENUM_MAPPING: bidict[enum.StrEnum, enum.IntEnum] = bidict(
    {
        TriggerMode.Auto: TimingMode.AUTO_TIMING,  # type: ignore
        TriggerMode.Trigger: TimingMode.TRIGGER_EXPOSURE,  # type: ignore
        TriggerMode.Gating: TimingMode.GATED,  # type: ignore
        TriggerMode.Trigger_Gating: TimingMode.TRIGGER_GATED,  # type: ignore
    }
)

DETECTOR_STATUS_MAPPING: bidict[enum.StrEnum, enum.IntEnum] = bidict(
    {
        DetectorStatus.Idle: RunStatus.IDLE,  # type: ignore
        DetectorStatus.Error: RunStatus.ERROR,  # type: ignore
        DetectorStatus.Waiting: RunStatus.WAITING,  # type: ignore
        DetectorStatus.RunFinished: RunStatus.RUN_FINISHED,  # type: ignore
        DetectorStatus.Transmitting: RunStatus.TRANSMITTING,  # type: ignore
        DetectorStatus.Running: RunStatus.RUNNING,  # type: ignore
        DetectorStatus.Stopped: RunStatus.STOPPED,  # type: ignore
    }
)

FILE_FORMAT_MAPPING: bidict[enum.StrEnum, enum.IntEnum] = bidict(
    {
        FileFormat.Binary: defs.fileFormat.BINARY,  # type: ignore
        FileFormat.HDF5: defs.fileFormat.HDF5,  # type: ignore
    }
)


def _min_frames_caught(value):
    if isinstance(value, list) and value and isinstance(value[0], list):
        return min(min(ports) for ports in value)
    return min(value) if isinstance(value, list) else value


def _reduce_with(fn):
    # slsdet returns a scalar when all modules agree and a list when they differ
    def reducer(value):
        return fn(value) if isinstance(value, list) else value

    return reducer


class MythenController(Controller):
    HARDWARE_DETAILS = "HardwareDetails"
    SOFTWARE_DETAILS = "SoftwareDetails"
    ACQUISITION = "Acquisition"
    MODULE_STATUS = "ModuleStatus"
    STATUS = "Status"
    POWER = "Power"

    ## Read Only Attributes ##

    firmware_version = AttrR(
        String(),
        io_ref=MythenAttributeIORef("firmwareversion"),
        group=SOFTWARE_DETAILS,
    )

    detector_server_version = AttrR(
        String(),
        io_ref=MythenAttributeIORef("detectorserverversion"),
        group=SOFTWARE_DETAILS,
    )
    # Read Only Attributes
    hardware_version = AttrR(
        String(),
        io_ref=MythenAttributeIORef("hardwareversion"),
        group=HARDWARE_DETAILS,
    )
    # This gives a list really but string will do for now
    hostname = AttrR(
        String(1000),
        io_ref=MythenAttributeIORef("hostname"),
        group=HARDWARE_DETAILS,
    )
    kernel_version = AttrR(
        String(), io_ref=MythenAttributeIORef("kernelversion"), group=SOFTWARE_DETAILS
    )
    client_version = AttrR(
        String(), io_ref=MythenAttributeIORef("clientversion"), group=SOFTWARE_DETAILS
    )
    receiver_version = AttrR(
        String(), io_ref=MythenAttributeIORef("rx_version"), group=SOFTWARE_DETAILS
    )

    # Max across modules: the slowest module decides when acquisition is done
    triggers_left = AttrR(
        Int(),
        io_ref=MythenAttributeIORef("triggersl", reduce=_reduce_with(max)),
        group=ACQUISITION,
    )

    # Max across modules: the slowest module decides when acquisition is done
    frames_left = AttrR(
        Int(),
        io_ref=MythenAttributeIORef("framesl", reduce=_reduce_with(max)),
        group=ACQUISITION,
    )

    module_geometry = AttrR(String(), group=HARDWARE_DETAILS)
    module_size = AttrR(String(), group=HARDWARE_DETAILS)
    detector_size = AttrR(String(), group=HARDWARE_DETAILS)

    detector_status = AttrR(
        Enum(DetectorStatus),
        io_ref=EnumAttributeIORef(DETECTOR_STATUS_MAPPING, DetectorStatus, "status"),
        group=STATUS,
    )

    frames_written = AttrR(
        Int(),
        io_ref=MythenAttributeIORef(
            "rx_framescaught",
            reduce=_min_frames_caught,
        ),
        group=ACQUISITION,
    )

    # Min across modules: frames completed by every module
    framecounter = AttrR(
        Int(),
        io_ref=MythenAttributeIORef("framecounter", reduce=_reduce_with(min)),
        group=ACQUISITION,
    )

    bad_channels = AttrR(
        Waveform(np.int32, shape=(MAX_BAD_CHANNELS,)),
        io_ref=BadChannelsAttributeIORef(update_period=10.0),
        group=ACQUISITION,
    )

    ## Read/Write Attributes ##

    bitdepth = AttrRW(
        Enum(BitDepth),
        io_ref=MythenAttributeIORef("dr"),
        group=ACQUISITION,
    )

    # Setting for which slsReceiver thread is enabled
    rx_arping = AttrRW(
        Bool(), io_ref=MythenAttributeIORef("rx_arping"), group=HARDWARE_DETAILS
    )

    # Fine as long as all gate values are the same, otherwise returns list
    exposure_time = AttrRW(
        Float(units="s", prec=3),
        io_ref=MythenAttributeIORef("exptime"),
        group=ACQUISITION,
    )
    period_between_frames = AttrRW(
        Float(units="s", prec=3),
        io_ref=MythenAttributeIORef("period"),
        group=ACQUISITION,
    )
    delay_after_trigger = AttrRW(
        Float(units="s", prec=3),
        io_ref=MythenAttributeIORef("delay"),
        group=ACQUISITION,
    )
    frames_per_acq = AttrRW(
        Int(), io_ref=MythenAttributeIORef("frames"), group=ACQUISITION
    )

    num_of_triggers = AttrRW(
        Int(), io_ref=MythenAttributeIORef("triggers"), group=ACQUISITION
    )

    high_voltage = AttrRW(
        Int(units="V"),
        io_ref=MythenAttributeIORef("highvoltage"),
        group=POWER,
    )

    trigger_mode = AttrRW(
        Enum(TriggerMode),
        io_ref=EnumAttributeIORef(TRIGGER_MODE_ENUM_MAPPING, TriggerMode, "timing"),
        group=ACQUISITION,
    )

    file_path = AttrRW(
        String(256),
        io_ref=MythenAttributeIORef("fpath"),
        group=ACQUISITION,
    )

    file_name = AttrRW(
        String(),
        io_ref=MythenAttributeIORef("fname"),
        group=ACQUISITION,
    )

    file_write = AttrRW(
        Bool(), io_ref=MythenAttributeIORef("fwrite"), group=ACQUISITION
    )

    file_format = AttrRW(
        Enum(FileFormat),
        io_ref=EnumAttributeIORef(FILE_FORMAT_MAPPING, FileFormat, "fformat"),
        group=ACQUISITION,
    )

    file_index = AttrRW(Int(), io_ref=MythenAttributeIORef("findex"), group=ACQUISITION)

    settings_path = AttrRW(
        String(256), io_ref=MythenAttributeIORef("settingspath"), group=ACQUISITION
    )

    # Don't poll as detector can't report back the filepath, rbv set on put
    bad_channels_filepath = AttrRW(
        String(256),
        io_ref=BadChannelsAttributeIORef(update_period=None),
        group=ACQUISITION,
    )

    def __init__(
        self, detector: Any, bad_channels_filepath: str | None = None
    ) -> None:
        # A configured slsdet.Mythen3 (local mode) or a RemoteMythen3 (shim mode).
        # Typed Any until stage 3 adds a Protocol both satisfy.
        self.detector = detector

        self._bad_channels_filepath = bad_channels_filepath  # applied in connect()
        self._acquisition_task: asyncio.Task | None = None
        # Kept as an attribute so _refresh_bad_channels can reuse its update()
        self._bad_channels_io = BadChannelsAttributeIO(
            self.detector, CHANNELS_PER_MODULE
        )

        super().__init__(
            ios=[
                MythenAttributeIO(self.detector),
                self._bad_channels_io,
                EnumAttributeIO(self.detector),
                TemperatureAttributeIO(self.detector),
                ThresholdAttributeIO(self.detector),
                CounterEnabledAttributeIO(self.detector),
                ModuleConnectedAttributeIO(self.detector),
            ]
        )

        # Re-read the channel list whenever a bad channels file is applied.
        # always=True so re-applying the same (edited) file still refreshes
        self.bad_channels_filepath.add_on_update_callback(
            self._refresh_bad_channels, always=True
        )

    async def _refresh_bad_channels(self, _path: str) -> None:
        # Same read as the 10s poll; errors are caught and printed by the IO so a
        # failed refresh doesn't fail the path set or IOC startup
        await self._bad_channels_io.update(self.bad_channels)

    async def initialise(self):

        # Get the last octet of hostname ip for clearer PV naming
        hostnames = self.detector.getHostname()
        module_octets = [host.split(".")[-1].zfill(3) for host in hostnames]

        # Get the list of temperatures
        temperature_list = self.detector.getTemperatureList()

        # Create a TemperatureHandler for each module temperature
        # sensor and group them under their list index
        for temperature_index in temperature_list:
            for module_index, octet in enumerate(module_octets):
                self.add_attribute(
                    f"Module{octet}Temp",
                    AttrR(
                        Int(units="\u00b0C"),
                        io_ref=TemperatureAttributeIORef(
                            module_index, temperature_index
                        ),
                        group=self.MODULE_STATUS,
                    ),
                )

        self._module_id_attrs = []
        # Make a PV for each module showing whether its detector server responds
        for module_index, octet in enumerate(module_octets):
            self.add_attribute(
                f"Module{octet}Connected",
                AttrR(
                    Bool(),
                    io_ref=ModuleConnectedAttributeIORef(module_index),
                    group=self.MODULE_STATUS,
                ),
            )
            module_id_attr = AttrR(String(), group=self.MODULE_STATUS)
            self.add_attribute(f"Module{octet}ModuleId", module_id_attr)
            self._module_id_attrs.append(module_id_attr)

        # Make threshold PVs for each counter
        for counter_index in range(3):
            self.add_attribute(
                f"threshold_{counter_index + 1}",
                AttrRW(
                    Int(units="eV"),
                    io_ref=ThresholdAttributeIORef(counter_index),
                    group=self.ACQUISITION,
                ),
            )
            self.add_attribute(
                f"counter_{counter_index + 1}_enabled",
                AttrRW(
                    Bool(),
                    io_ref=CounterEnabledAttributeIORef(counter_index),
                    group=self.ACQUISITION,
                ),
            )

    # Once initialisation is complete, fetch the module and detector geometry
    async def connect(self):
        detector_size = self.detector.detsize
        module_size = self.detector.module_size
        module_geometry = self.detector.module_geometry
        await self.detector_size.update(f"{detector_size.x} by {detector_size.y}")
        await self.module_geometry.update(
            f"{module_geometry.x} wide by {module_geometry.y} high"
        )
        await self.module_size.update(f"{module_size[0]} by {module_size[1]}")
        module_ids = self.detector.getModuleId()
        for module_id_attr, module_id in zip(
            self._module_id_attrs, module_ids, strict=True
        ):
            await module_id_attr.update(f"{module_id:03d}")
        await super().connect()
        await self.file_name.put("test")
        # Apply path to detector at startup
        if self._bad_channels_filepath:
            self.detector.badchannels = self._bad_channels_filepath
            await self.bad_channels_filepath.update(self._bad_channels_filepath)

    @command(group=ACQUISITION)
    async def acquisition_start(self) -> None:
        # Start receiver listener for detector packets
        # and create a data file (if file write enabled)
        self.detector.rx_start()
        # Start detector acquisition. Automatically returns
        # to idle at the end of acquisition.
        self.detector.start()
        # Hack as Acquire doesn't work as expected, so wait in bg then send rx_stop
        # await asyncio.to_thread(self.detector.acquire)
        # self.detector.acquire()
        self._acquisition_task = asyncio.create_task(self._finish_acquisition())

    ACQUIRING_STATUSES = (
        RunStatus.RUNNING,  # type: ignore
        RunStatus.TRANSMITTING,  # type: ignore
        RunStatus.WAITING,  # type: ignore
    )

    async def _finish_acquisition(self) -> None:
        # Wait for the detector to finish acquiring
        # TODO: could wrap this "await asyncio.to_thread(self.detector.acquire)"
        # to stop blocking event loop, but then can't cancel task
        try:
            while any(
                status in self.ACQUIRING_STATUSES
                for status in self.detector.getDetectorStatus()
            ):
                await asyncio.sleep(0.5)
            # Stop receiver listener for detector data packets
            # and close current data file (if file write enabled)
            self.detector.rx_stop()
            if self.detector.fwrite:
                self.detector.findex += 1
        except Exception as e:
            # e.g. shim restarted mid-acquisition. CancelledError is not an
            # Exception, so acquisition_stop can still cancel this task.
            print(
                f"Acquisition did not finish cleanly: {e}. "
                "Use AcquisitionStop / ClearBusyFlag once the detector is reachable."
            )


    @command(group=ACQUISITION)
    async def acquisition_stop(self) -> None:
        if self._acquisition_task is not None:
            self._acquisition_task.cancel()
            self._acquisition_task = None
        # Abort detector acquisition, stop server
        self.detector.stop()
        # Stop receiver listener for detector data packets
        # and close current data file (if file write enabled)
        self.detector.rx_stop()
        # If acquisition was aborted during the acquire
        # command, clear the acquiring flag in shared
        # memory ready for starting the next acquisition
        self.detector.clearbusy()

    @command(group=ACQUISITION)
    async def soft_trigger(self) -> None:
        self.detector.trigger()

    @command(group=ACQUISITION)
    async def clear_busy_flag(self) -> None:
        self.detector.clearbusy()
