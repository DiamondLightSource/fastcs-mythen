"""Interface for ``python -m fastcs_jungfrau``."""

from pathlib import Path
from typing import Optional

import typer
from fastcs.launch import FastCS
from fastcs.logging import LogLevel, configure_logging
from fastcs.transports.epics import EpicsGUIOptions
from fastcs.transports.epics.ca import EpicsCATransport
from slsdet import Mythen3

from fastcs_mythen import __version__
from fastcs_mythen.controllers.mythen_controller import MythenController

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


@app.command()
def ioc(
    pv_prefix: str = typer.Argument(),
    config: str = typer.Option(help="Path to the config file"),
    bad_channels: str | None = typer.Option(
        None, help="Path to the bad channels file, omit to leave current mask unchanged"
    ),
):
    # Configure logging
    configure_logging(LogLevel.TRACE)

    detector = Mythen3()
    detector.config = config
    controller = MythenController(detector, bad_channels_filepath=bad_channels)


    ui_path = Path.cwd() / "opi"

    # ...some IOC options...
    options = EpicsCATransport(
        gui=EpicsGUIOptions(output_dir=ui_path, title=f"Mythen - {pv_prefix}"),
    )
    controller.set_path([pv_prefix])

    # ...and pass them both to FastCS
    launcher = FastCS(controller, [options])
    print(launcher.controller_apis)
    launcher.run()


# Run with 'python -m fastcs_mythen'
# (after activating the venv)
if __name__ == "__main__":
    app()
