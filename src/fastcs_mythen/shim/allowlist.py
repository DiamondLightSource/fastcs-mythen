GET_NAMES = frozenset({
    "clientversion", "delay", "detectorserverversion", "dr", "exptime", "fformat",
    "findex", "firmwareversion", "fname", "fpath", "framecounter", "frames",
    "framesl", "fwrite", "hardwareversion", "highvoltage", "hostname",
    "kernelversion", "period", "rx_arping", "rx_framescaught", "rx_version",
    "settingspath", "status", "timing", "triggers", "triggersl",
    "detsize", "module_size", "module_geometry", "badchannels",
})
SET_NAMES = frozenset({
    "dr", "rx_arping", "exptime", "period", "delay", "frames", "triggers",
    "highvoltage", "timing", "fpath", "fname", "fwrite", "fformat", "findex",
    "settingspath", "badchannels", "threshold",
})
CALL_NAMES = frozenset({
    "getHostname", "getTemperatureList", "getTemperature", "getModuleId",
    "getDetectorStatus", "getCounterMask", "setCounterMask",
    "getAllThresholdEnergy", "rx_start", "start", "rx_stop", "stop",
    "clearbusy", "trigger",
})
PATH_NAMES = frozenset({"fpath", "settingspath", "badchannels"})
SLOW_CALLS = frozenset({"rx_start", "start"})
