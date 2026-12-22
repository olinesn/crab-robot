import pytest

from crab.model import RobotModel
from helpers import Bench


@pytest.fixture
def model():
    """The robot file as it is in git: no local.toml, no calibration."""
    return RobotModel.load(local=None, calibration=None)


@pytest.fixture
def bench(model):
    """A controller on a simulated body, with a clock the test moves by hand."""
    return Bench(model)
