import pytest

from crab import __main__ as cli
from crab.model import RobotModel
from helpers import Bench


@pytest.fixture(autouse=True)
def no_settings_of_this_robots_own(tmp_path, monkeypatch):
    """On the robot's Pi, a local.toml (its PIN) and a calibration.json sit next to the program. The
    commands a test runs must neither read them nor write to them, so each test gets a place with no
    such files. A test about these files names its own."""
    nowhere = tmp_path / "no-such-folder"
    monkeypatch.setattr(cli, "LOCAL_CONFIG", nowhere / "local.toml")
    monkeypatch.setattr(cli, "CALIBRATION", nowhere / "calibration.json")


@pytest.fixture
def model():
    """The robot file as it is in git: no local.toml, no calibration."""
    return RobotModel.load(local=None, calibration=None)


@pytest.fixture
def bench(model):
    """A controller on a simulated body, with a clock the test moves by hand."""
    return Bench(model)
