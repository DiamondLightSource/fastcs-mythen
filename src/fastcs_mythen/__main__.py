"""Interface for ``python -m fastcs_mythen``."""

import logging
import os
import signal
import threading
from pathlib import Path
from typing import Annotated, Any, Optional

import typer
from fastcs.launch import FastCS
from fastcs.logging import LogLevel, configure_logging
from fastcs.transports.epics import EpicsGUIOptions
from fastcs.transports.epics.ca import EpicsCATransport
from slsdet import Mythen3

from fastcs_mythen import __version__
from fastcs_mythen.controllers.mythen_controller import MythenController
from fastcs_mythen.shim.client import RemoteMythen3
from fastcs_mythen.shim.server import ShimServer

__all__ = ["main"]

app = typer.Typer()


def version_callback(value: bool):
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    # TODO: typer does not support `bool | None` yet
    # https://github.com/tiangolo/typer/issues/533
    version: Optional[bool] = typer.Option(  # noqa
        None,
        "--version",
        callback=version_callback,
        is_eager=True,
        help="Print the version and exit",
    ),
):
    pass


@app.command("ioc")
def ioc_cmd(
    pv_prefix: str = typer.Argument(),
    config: str | None = typer.Option(
        None,
        help="slsdet config file. Local mode: this process owns the detector",
    ),
    shim: str | None = typer.Option(
        None,
        help="Address of a running shim, e.g. tcp://bl11i-ea-serv-01:21962. "
        "Shim mode: the shim owns the detector",
    ),
    bad_channels: str | None = typer.Option(
        None,
        help="Path to the bad channels file, omit to leave current mask unchanged",
    ),
):
    if (config is None) == (shim is None):
        raise typer.BadParameter("Give exactly one of --config or --shim")

    # Configure logging
    configure_logging(LogLevel.TRACE)

    detector: Any

    if shim is not None:
        detector = RemoteMythen3(shim)
    else:
        detector = Mythen3()
        detector.config = config

    controller = MythenController(
        detector,
        bad_channels_filepath=bad_channels,
    )

    ui_path = Path.cwd() / "opi"

    # ...some IOC options...
    options = EpicsCATransport(
        gui=EpicsGUIOptions(
            output_dir=ui_path,
            title=f"Mythen - {pv_prefix}",
        ),
    )

    controller.set_path([pv_prefix])

    # ...and pass them both to FastCS
    launcher = FastCS(controller, [options])

    print(launcher.controller_apis)
    launcher.run()


@app.command("shim")
def shim_cmd(
    config: str = typer.Option(
        help="slsdet config file loaded by the shim",
    ),
    bind: str = typer.Option(
        "tcp://0.0.0.0:21962",
        help="ZMQ address the shim listens on",
    ),
    allow_path: Annotated[
        list[Path] | None,
        typer.Option(
            "--allow-path",
            help="Directory that fpath/settingspath/badchannels may be set under. "
            "Repeat for several. With none, every path set is rejected",
        ),
    ] = None,
    timeout: float = typer.Option(
        5.0,
        help="Seconds allowed per detector call",
    ),
    start_timeout: float = typer.Option(
        30.0,
        help="Seconds allowed for slow calls (start, rx_start)",
    ),
    log_level: str = typer.Option(
        "INFO",
        help="DEBUG, INFO, WARNING or ERROR",
    ),
):
    """Own the Mythen3 on the DAQ host and serve it to a remote IOC over ZMQ."""

    logging.basicConfig(
        level=log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    log = logging.getLogger("fastcs_mythen.shim")

    # realpath once here, so symlinks can't be used to escape the prefixes later
    prefixes = [Path(os.path.realpath(p)) for p in (allow_path or [])]

    if not prefixes:
        log.warning("No --allow-path given: all path sets will be rejected")

    detector = Mythen3()
    detector.config = config

    server = ShimServer(
        detector,
        bind,
        prefixes,
        timeout=timeout,
        start_timeout=start_timeout,
    )

    # systemd/procServ stop us with SIGTERM;
    # treat it (and Ctrl-C) as a clean stop
    stop = threading.Event()

    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    server.serve_forever(stop)

    log.info("shim stopped")


# Run with 'python -m fastcs_mythen'
# (after activating the venv)
if __name__ == "__main__":
    app()
