[![CI](https://github.com/DiamondLightSource/fastcs-mythen/actions/workflows/ci.yml/badge.svg)](https://github.com/DiamondLightSource/fastcs-mythen/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/DiamondLightSource/fastcs-mythen/branch/main/graph/badge.svg)](https://codecov.io/gh/DiamondLightSource/fastcs-mythen)
[![PyPI](https://img.shields.io/pypi/v/fastcs-mythen.svg)](https://pypi.org/project/fastcs-mythen)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://www.apache.org/licenses/LICENSE-2.0)

# fastcs_mythen

Mythen Detector FastCS implementation

A [FastCS](https://github.com/DiamondLightSource/FastCS) EPICS IOC for the
Dectris Mythen3 detector, built on the PSI
[slsDetectorPackage](https://github.com/slsdetectorgroup/slsDetectorPackage)
Python API (`slsdet`).

What            | Where
:---:           | :---:
Source          | <https://github.com/DiamondLightSource/fastcs-mythen>
PyPI            | `pip install fastcs-mythen`
Docker          | `docker run ghcr.io/diamondlightsource/fastcs-mythen:latest`
Releases        | <https://github.com/DiamondLightSource/fastcs-mythen/releases>

## Running

The IOC can own the detector itself (local mode), or talk to a small shim
process that owns it on the DAQ host (shim mode). Give `ioc` exactly one of
`--config` or `--shim`.

### Local mode

The IOC process creates the `slsdet.Mythen3` and loads the config file. Use this
when the IOC runs on a host that can reach the detector and receiver directly.

```
fastcs-mythen ioc BL11I-EA-DET-09 --config /path/to/mythen.config
```

### Shim mode

slsdet keeps per-detector state in shared memory (`/dev/shm`) on the machine that
creates the `Mythen3`, and expects one owner per detector. In shim mode that owner
is `fastcs-mythen shim` on the DAQ host; the IOC (for example in Kubernetes) sends
it each detector call over ZMQ.

```
  IOC (Kubernetes)                        DAQ host
  fastcs-mythen ioc ... --shim  ──ZMQ──►  fastcs-mythen shim --config ...
  RemoteMythen3                  :21962   slsdet.Mythen3 ──► detector, receiver
```

On the DAQ host:

```
fastcs-mythen shim \
    --config /path/to/mythen.config \
    --allow-path <data dir, possibly /dls/i11/data> \
    --allow-path <settings dir, possibly /dls_sw/i11/software/mythen/settings>
```

Then on the IOC side:

```
fastcs-mythen ioc BL11I-EA-DET-09 --shim tcp://bl11i-ea-serv-01:21962
```

In shim mode, `--bad-channels` is a path on the DAQ host, and must be under one
of the shim's `--allow-path` directories; otherwise the IOC fails at startup.

`shim` options:

Option | Default | Meaning
:--- | :--- | :---
`--config` | (required) | slsdet config file
`--bind` | `tcp://0.0.0.0:21962` | ZMQ address to listen on
`--allow-path` | none | Directory that `fpath`, `settingspath` and `badchannels` may be set under. Repeat for several. With none, every path change is rejected
`--timeout` | 5 | Seconds allowed for one detector call
`--start-timeout` | 30 | Seconds allowed for `start` / `rx_start`
`--log-level` | INFO | DEBUG, INFO, WARNING or ERROR

The shim only accepts the attributes and methods the IOC actually uses (see
`src/fastcs_mythen/shim/allowlist.py`); anything else is refused. It stops
cleanly on SIGTERM or Ctrl-C. If the shim is restarted, the IOC reports the
detector as unavailable and reconnects automatically once it is back.

Run only one owner per detector: do not start a local-mode IOC and a shim (or
two shims) for the same detector at the same time.

> [!WARNING]
> The ZMQ link between the IOC and the shim has **no authentication or
> encryption**. Anyone who can reach the shim's port can read and change detector
> settings and start acquisitions. Only expose it on a trusted network (for
> example, the beamline network), and use `--bind` and host firewall rules to
> limit who can connect.

### Other commands

```
fastcs-mythen --version
fastcs-mythen ioc --help
fastcs-mythen shim --help
```
