"""The two files that install the program on the Pi: setup_pi.sh and crab-robot.service.

They can't be run here (they need a Pi and sudo). What can be checked is that they agree with
the program they install: the commands exist, the names match, nothing it needs is left out.
"""
import ast
import os
import re
import shlex
import shutil
import subprocess
import sys

import pytest

from crab import __main__ as cli
from crab.model import CODE_DIR

SETUP = (CODE_DIR / "setup_pi.sh").read_text()
SERVICE = (CODE_DIR / "crab-robot.service").read_text()

# What the program imports that Python doesn't come with -> the Raspberry Pi OS package it is in.
PACKAGES = {"aiohttp": "python3-aiohttp", "evdev": "python3-evdev", "gpiozero": "python3-gpiozero",
            "picamera2": "python3-picamera2", "libcamera": "python3-picamera2",     # comes with it
            "PIL": None}                                                            # only for --sim


def setting(name):
    """Every value the service file gives for one setting."""
    return re.findall(rf"^{name}=(.*)$", SERVICE, re.MULTILINE)


def crab_command(line):
    """'/usr/bin/python3 -m crab --port 80' -> what the program makes of '--port 80'."""
    words = shlex.split(line)
    assert words[:3] == ["/usr/bin/python3", "-m", "crab"], line
    return cli.parser().parse_intermixed_args(words[3:])


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_the_setup_script_is_valid_shell():
    result = subprocess.run(["bash", "-n", str(CODE_DIR / "setup_pi.sh")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_service_runs_the_robot_and_lets_go_of_the_servos_however_it_ends():
    (start,) = setting("ExecStart")
    run = crab_command(start)
    assert run.command == "run" and run.port == 80 and not run.sim
    assert "CAP_NET_BIND_SERVICE" in setting("AmbientCapabilities")[0], "port 80 without being root"

    (after,) = setting("ExecStopPost")
    assert crab_command(after).command == "release"
    assert setting("Restart") == ["always"]


def test_the_watchdog_gives_the_loop_several_chances_and_is_listened_to():
    (seconds,) = setting("WatchdogSec")
    assert 2 <= float(seconds) <= 10, "the loop reports twice a second; a hang must not last long"
    assert setting("NotifyAccess") == ["main"], "or systemd ignores the reports and restarts it every time"


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("sed") is None, reason="needs bash and sed")
def test_setup_fills_in_every_blank_of_the_service_file(tmp_path):
    # the very line of setup_pi.sh that does it, up to where the result is piped to sudo
    (fill,) = re.findall(r"^(sed .* crab-robot\.service) \| sudo tee (\S+)", SETUP, re.MULTILINE)
    command, installed_as = fill
    shutil.copy(CODE_DIR / "crab-robot.service", tmp_path)
    result = subprocess.run(["bash", "-c", command], cwd=tmp_path, capture_output=True, text=True,
                            env={**os.environ, "USER": "robot"})
    assert result.returncode == 0, result.stderr
    filled = result.stdout
    assert "__" not in filled, "a blank was left"
    assert "User=robot\n" in filled
    assert f"WorkingDirectory={tmp_path.resolve()}\n" in filled or f"WorkingDirectory={tmp_path}\n" in filled
    assert set(re.findall(r"__[A-Z]+__", SERVICE)) == {"__DIR__", "__USER__"}
    assert installed_as == "/etc/systemd/system/crab-robot.service"


def test_one_name_for_the_service_everywhere():
    assert "sudo systemctl enable crab-robot" in SETUP
    assert "sudo systemctl stop crab-robot" in cli.BUSY_HINT, "the hint the program gives when the board is busy"
    assert "sudo systemctl stop crab-robot" in SETUP, "and setup says it too"


def test_setup_installs_everything_the_program_imports():
    wanted = set()
    for path in (CODE_DIR / "crab").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                wanted |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                wanted.add(node.module.split(".")[0])
    wanted -= set(sys.stdlib_module_names) | {"crab"}
    assert wanted, "the scan found the imports"
    assert wanted <= set(PACKAGES), f"new import(s) {wanted - set(PACKAGES)}: add the package to setup_pi.sh"
    installed = set(re.findall(r"python3-[a-z0-9]+", SETUP))
    for module in wanted:
        if PACKAGES[module]:
            assert PACKAGES[module] in installed, f"{module} needs {PACKAGES[module]}"
    assert "python3-lgpio" in installed, "gpiozero needs it to reach the pins on a Pi 5"


def test_setup_gives_the_user_the_groups_the_program_needs():
    (groups,) = re.findall(r"usermod -aG (\S+) ", SETUP)
    assert set(groups.split(",")) >= {"i2c", "gpio", "input", "video"}     # servo boards, pins, pad, camera
