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


# How the property tests (tests/test_*_properties.py) pick their inputs. Without Hypothesis they are skipped.
try:
    import os

    from hypothesis import HealthCheck, Phase, settings
except ImportError:
    pass
else:
    # ci, the default: the same inputs every run, so that a required check never goes red at random
    settings.register_profile("ci", max_examples=100, derandomize=True, deadline=None, database=None,
                              suppress_health_check=[HealthCheck.too_slow])
    # explore: new inputs every run and many more of them, to look for new failures; never in CI
    settings.register_profile("explore", max_examples=5000, derandomize=False, deadline=None, database=None,
                              suppress_health_check=[HealthCheck.too_slow], print_blob=True)
    # mutation: the same inputs as ci, without making a failure smaller first; for judging planted bugs
    settings.register_profile("mutation", parent=settings.get_profile("ci"), phases=set(Phase) - {Phase.shrink})
    settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
