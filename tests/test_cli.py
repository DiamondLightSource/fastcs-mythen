import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from fastcs_mythen import __main__ as cli
from fastcs_mythen import __version__

runner = CliRunner()


def test_cli_version():
    cmd = [sys.executable, "-m", "fastcs_mythen", "--version"]
    assert subprocess.check_output(cmd).decode().strip() == __version__


class FakeMythen3:
    def __init__(self):
        self.config = None


class Recorder:
    """Stands in for a class; remembers how it was constructed."""

    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self

    def set_path(self, path):  # ioc() calls this on the "controller"
        pass


class FakeFastCS:
    def __init__(self, controller, transports):
        self.controller_apis = "fake apis"
        self.ran = False

    def run(self):
        self.ran = True


@pytest.fixture
def ioc_fakes(monkeypatch):
    controller = Recorder()
    remote = Recorder()
    made = []

    def fake_mythen3():
        det = FakeMythen3()
        made.append(det)
        return det

    monkeypatch.setattr(cli, "MythenController", controller)
    monkeypatch.setattr(cli, "RemoteMythen3", remote)
    monkeypatch.setattr(cli, "Mythen3", fake_mythen3)
    monkeypatch.setattr(cli, "FastCS", FakeFastCS)
    monkeypatch.setattr(cli, "configure_logging", lambda level: None)

    return controller, remote, made


@pytest.mark.parametrize(
    "extra",
    [
        [],  # neither
        ["--config", "x.config", "--shim", "tcp://h:21962"],  # both
    ],
)
def test_ioc_needs_exactly_one_of_config_or_shim(ioc_fakes, extra):
    controller, remote, made = ioc_fakes

    result = runner.invoke(cli.app, ["ioc", "PREFIX", *extra])

    assert result.exit_code == 2
    assert "exactly one of --config or --shim" in result.output
    assert not controller.calls and not remote.calls and not made


def test_ioc_local_mode(ioc_fakes):
    controller, remote, made = ioc_fakes

    result = runner.invoke(cli.app, ["ioc", "PREFIX", "--config", "x.config"])

    assert result.exit_code == 0, result.output
    assert len(made) == 1 and made[0].config == "x.config"
    assert not remote.calls

    ((args, kwargs),) = controller.calls

    assert args == (made[0],)
    assert kwargs == {"bad_channels_filepath": None}


def test_ioc_shim_mode(ioc_fakes):
    controller, remote, made = ioc_fakes

    result = runner.invoke(
        cli.app,
        ["ioc", "PREFIX", "--shim", "tcp://h:21962", "--bad-channels", "bc.txt"],
    )

    assert result.exit_code == 0, result.output
    assert not made  # no local Mythen3 in shim mode
    assert remote.calls == [(("tcp://h:21962",), {})]

    ((args, kwargs),) = controller.calls

    assert args == (remote,)
    assert kwargs == {"bad_channels_filepath": "bc.txt"}


class FakeServer:
    instances = []

    def __init__(self, det, bind, prefixes, timeout, start_timeout):
        self.det, self.bind, self.prefixes = det, bind, prefixes
        self.timeout, self.start_timeout = timeout, start_timeout
        FakeServer.instances.append(self)

    def serve_forever(self, stop):
        self.stop = stop


@pytest.fixture
def shim_fakes(monkeypatch):
    FakeServer.instances.clear()
    handlers = {}

    monkeypatch.setattr(cli, "Mythen3", FakeMythen3)
    monkeypatch.setattr(cli, "ShimServer", FakeServer)

    # Don't replace pytest's real SIGINT handler; just record what would be set
    monkeypatch.setattr(
        cli.signal,
        "signal",
        lambda sig, h: handlers.update({sig: h}),
    )

    return handlers


def test_shim_command(shim_fakes, tmp_path):
    real = tmp_path / "data"
    real.mkdir()

    link = tmp_path / "link"
    link.symlink_to(real)

    result = runner.invoke(
        cli.app,
        [
            "shim",
            "--config",
            "x.config",
            "--bind",
            "tcp://127.0.0.1:5555",
            "--allow-path",
            str(link),
            "--allow-path",
            str(tmp_path / "other"),
            "--timeout",
            "2",
        ],
    )

    assert result.exit_code == 0, result.output

    (server,) = FakeServer.instances

    assert server.det.config == "x.config"
    assert server.bind == "tcp://127.0.0.1:5555"

    # Symlink resolved to its real target; every prefix is realpath'd
    assert server.prefixes == [
        Path(os.path.realpath(real)),
        Path(os.path.realpath(tmp_path / "other")),
    ]

    assert server.timeout == 2.0 and server.start_timeout == 30.0

    # SIGTERM handler sets the stop event the server was given
    assert not server.stop.is_set()

    shim_fakes[signal.SIGTERM](signal.SIGTERM, None)

    assert server.stop.is_set()


def test_shim_defaults_and_no_allow_path(shim_fakes):
    result = runner.invoke(cli.app, ["shim", "--config", "x.config"])

    assert result.exit_code == 0, result.output

    (server,) = FakeServer.instances

    assert server.bind == "tcp://0.0.0.0:21962"
    assert server.prefixes == []


def test_shim_requires_config(shim_fakes):
    result = runner.invoke(cli.app, ["shim"])

    assert result.exit_code == 2
    assert not FakeServer.instances
