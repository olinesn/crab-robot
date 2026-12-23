"""The files that put the program on the Pi: setup_pi.sh, crab-robot.service and deploy.sh.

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
HUNG_S = 30         # deploy.sh takes about a second here. One that hangs fails its test, not the whole run

# What the program and its tests import that Python doesn't come with -> the Raspberry Pi OS package it is in.
PACKAGES = {"aiohttp": "python3-aiohttp", "evdev": "python3-evdev", "gpiozero": "python3-gpiozero",
            "dbus": "python3-dbus",     # asks a pad over Bluetooth whether it is still there
            "gpiod": "python3-libgpiod",        # the ultrasonic sensor's two pins
            "picamera2": "python3-picamera2", "libcamera": "python3-picamera2",     # comes with it
            "PIL": "python3-pil",       # the test card of --sim, which bench step 1b runs on the Pi
            "pytest": "python3-pytest", "_pytest": "python3-pytest",        # step 1b runs the tests there too
            "hypothesis": "python3-hypothesis"}


@pytest.fixture
def bench_test():
    """The bench checklist. It is in the repository but not on the Pi: deploy.sh copies only this folder."""
    path = CODE_DIR.parent / "bench-test.md"
    if not path.exists():
        pytest.skip("bench-test.md is not copied to the robot")
    return path.read_text()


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


def commands_run(script):
    """The lines of a shell script that do something: no comments, and not what it only prints."""
    return [line.strip() for line in script.splitlines()
            if line.strip() and not line.strip().startswith(("#", "echo "))]


def test_one_name_for_the_service_everywhere():
    assert "sudo systemctl stop crab-robot" in cli.BUSY_HINT, "the hint the program gives when the board is busy"
    assert "sudo systemctl stop crab-robot" in SETUP, "and setup says it too"
    assert "sudo systemctl enable --now crab-robot" in SETUP, "setup tells the owner how to switch it on"


def test_setup_installs_the_program_but_does_not_switch_it_on():
    """A robot fresh from setup has passed no check yet, so nothing may start it at boot. (And on a Pi
    with no robot attached, as in bench step 1b, the program would only fail and restart for ever.)"""
    assert not [line for line in commands_run(SETUP) if "systemctl enable" in line or "systemctl start" in line]


def test_the_bench_checklist_switches_the_program_on_after_its_checks(bench_test):
    assert "sudo systemctl enable --now crab-robot" in bench_test, "the checklist is where it gets switched on"
    switch_on = bench_test.index("sudo systemctl enable --now crab-robot")
    for earlier in ("**2. ", "**3. ", "**4. ", "**5. ", "**6. ", "**7. ", "**8. "):
        assert bench_test.index(earlier) < switch_on, \
            f"step {earlier.strip('* .')} comes before the program runs at boot"


def test_the_bench_checklist_runs_the_tests_on_the_pi_before_any_robot_is_attached(bench_test):
    assert bench_test.index("bash setup_pi.sh") < bench_test.index("python3 -m pytest -q") < bench_test.index("**2. ")


def test_setup_gives_the_app_a_pin_with_a_command_the_program_has():
    (line,) = [line for line in commands_run(SETUP) if "-m crab" in line]
    words = shlex.split(line)
    assert words[:3] == ["python3", "-m", "crab"]
    assert cli.parser().parse_intermixed_args(words[3:]).command == "pin"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_the_update_script_is_valid_shell():
    result = subprocess.run(["bash", "-n", str(CODE_DIR / "deploy.sh")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("rsync") is None, reason="needs bash and rsync")
def test_an_update_copies_the_program_and_never_touches_the_robots_own_settings(tmp_path):
    # a copy of the script in a stand-in code folder, sent to a stand-in for the folder on the Pi
    mine = tmp_path / "code"
    (mine / "crab" / "__pycache__").mkdir(parents=True)
    shutil.copy(CODE_DIR / "deploy.sh", mine)
    (mine / "crab" / "__main__.py").write_text("print('new program')\n")
    (mine / "crab" / "__pycache__" / "old.pyc").write_text("junk")
    (mine / "local.toml").write_text('[server]\npin = "111111"   # my desk copy\n')
    (mine / "calibration.json").write_text('{"offsets_deg": {}, "source": "my desk copy"}')

    pi = tmp_path / "pi" / "crab-robot"
    (pi / "crab").mkdir(parents=True)
    (pi / "crab" / "__main__.py").write_text("print('old program')\n")
    (pi / "local.toml").write_text('[server]\npin = "654321"   # this robot\n')
    (pi / "calibration.json").write_text('{"offsets_deg": {"RF.coxa": 2.5}, "source": "this robot"}')

    result = subprocess.run(["bash", str(mine / "deploy.sh"), "--to", str(pi)], capture_output=True, text=True,
                            timeout=HUNG_S)
    assert result.returncode == 0, result.stderr
    assert (pi / "crab" / "__main__.py").read_text() == "print('new program')\n"
    assert "this robot" in (pi / "local.toml").read_text(), "the robot's PIN and settings were overwritten"
    assert "this robot" in (pi / "calibration.json").read_text(), "the robot's calibration was overwritten"
    assert not (pi / "crab" / "__pycache__").exists()

    fresh = tmp_path / "fresh-pi" / "crab-robot"                 # a first copy, to a folder that isn't there yet
    result = subprocess.run(["bash", str(mine / "deploy.sh"), "--to", str(fresh)], capture_output=True, text=True,
                            timeout=HUNG_S)
    assert result.returncode == 0, result.stderr
    assert (fresh / "crab" / "__main__.py").exists()
    assert not (fresh / "local.toml").exists() and not (fresh / "calibration.json").exists(), \
        "a desk copy's settings must not become the robot's"


class PretendPi:
    """A Pi for deploy.sh to reach. `ssh` runs what it is given right here, in a folder that stands in
    for the Pi's home, so the script, its rsync and the commands it sends over are all the real ones.
    Only systemctl, sudo, journalctl and sleep are stand-ins; what is asked of them is written down.
    Every test that gives deploy.sh an address goes through here: it must never reach a real robot. (And
    a name that ends in .invalid belongs to no computer anywhere.)"""

    ADDRESS = "pi@robot.invalid"

    SSH = """#!/bin/bash
while [ $# -gt 0 ]; do
  case "$1" in -l) shift 2;; -t) export PI_TERMINAL=yes; shift;; -*) shift;; *) break;; esac
done
shift                       # the address
case "$PI_PROGRAM $*" in "out of reach"*systemctl*) echo "ssh: connection lost" >&2; exit 255;; esac
cd "$PI_HOME" && exec bash -c "$*"
"""
    # As on the robot's Pi: sudo wants a password, and can only ask for it when ssh was given a terminal.
    SUDO = """#!/bin/bash
[ "$PI_TERMINAL" = yes ] || { echo "sudo: a terminal is required to read the password" >&2; exit 1; }
exec "$@"
"""
    SYSTEMCTL = """#!/bin/bash
echo "systemctl $*" >> "$PI_LOG"
case "$1" in
  is-active)  if [ "$PI_PROGRAM" = running ]; then state=active; else state=inactive; fi
              [ "$2" = --quiet ] || echo $state
              [ $state = active ] || exit 3;;
  is-enabled) [ "$PI_PROGRAM" != "not switched on" ];;
  *)          exit "${PI_SYSTEMCTL_FAILS:-0}";;
esac
"""

    def __init__(self, folder):
        self.home, self.bin, self.log = folder / "home", folder / "bin", folder / "log"
        self.home.mkdir(parents=True)
        self.bin.mkdir()
        for name, script in {"ssh": self.SSH, "systemctl": self.SYSTEMCTL, "sudo": self.SUDO,
                             "journalctl": "#!/bin/bash\necho the newest lines of the log\n",
                             "sleep": "#!/bin/bash\n"}.items():
            (self.bin / name).write_text(script)
            (self.bin / name).chmod(0o755)

    def deploy(self, *words, program, fails=0):
        """Run deploy.sh with these words. -> (its result, what systemctl was told to do)"""
        self.log.write_text("")
        env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "PI_HOME": str(self.home),
               "PI_LOG": str(self.log), "PI_PROGRAM": program, "PI_SYSTEMCTL_FAILS": str(fails)}
        for name in ("RSYNC_RSH", "PI_TERMINAL"):
            env.pop(name, None)
        result = subprocess.run(["bash", str(CODE_DIR / "deploy.sh"), *words], env=env, capture_output=True,
                                text=True, timeout=HUNG_S)
        asked = [line for line in self.log.read_text().splitlines() if not line.startswith("systemctl is-")]
        return result, asked

    def has_the_program(self, folder="crab-robot"):
        return (self.home / folder / "crab" / "__main__.py").exists()


needs_rsync = pytest.mark.skipif(shutil.which("bash") is None or shutil.which("rsync") is None,
                                 reason="needs bash and rsync")


@needs_rsync
@pytest.mark.parametrize("words", [
    [], ["--to"], ["--delete"], ["--restart"], ["--restart", "--to", "somewhere"],
    [PretendPi.ADDRESS, "--delete"], [PretendPi.ADDRESS, "robot", "extra"]])
def test_the_update_script_asks_for_an_address_instead_of_guessing(tmp_path, words):
    pi = PretendPi(tmp_path)
    result, asked = pi.deploy(*words, program="running")
    assert result.returncode == 2 and "for example" in result.stderr
    assert not list(pi.home.iterdir()) and asked == [], "nothing was copied or restarted"


@needs_rsync
@pytest.mark.parametrize("program", ["running", "stopped", "not switched on"])
def test_an_update_leaves_the_robot_program_alone(tmp_path, program):
    """Stopping the program makes a standing robot sit down and go limp, so copying must never do it."""
    pi = PretendPi(tmp_path)
    result, asked = pi.deploy(PretendPi.ADDRESS, program=program)
    assert result.returncode == 0, result.stderr
    assert pi.has_the_program()
    assert asked == [], "nothing was started, stopped or restarted"
    assert ("still runs the old code" in result.stdout) == (program == "running")
    assert ("--restart" in result.stdout) == (program == "running"), "how to restart it, when there is something to"


@needs_rsync
def test_the_restart_command_an_update_suggests_restarts_the_program_once(tmp_path):
    pi = PretendPi(tmp_path)
    result, _ = pi.deploy(PretendPi.ADDRESS, "robot", program="running")
    assert pi.has_the_program("robot")
    (command,) = re.findall(r"^ *(bash \S*deploy\.sh --restart .*)$", result.stdout, re.MULTILINE)
    assert "resting" in result.stdout, "it says to look first whether the robot is down"
    again, asked = pi.deploy(*shlex.split(command)[2:], program="running")
    assert again.returncode == 0, again.stderr
    assert asked == ["systemctl restart crab-robot"]
    assert "the newest lines of the log" in again.stdout
    assert sorted(p.name for p in pi.home.iterdir()) == ["robot"], "the same folder on the Pi"


@needs_rsync
@pytest.mark.parametrize("words", [("--restart", PretendPi.ADDRESS), (PretendPi.ADDRESS, "--restart")])
def test_a_restart_that_was_asked_for_only_restarts_a_running_program(tmp_path, words):
    """Stopped may mean that a bench command is holding a pose: starting the program would drop it."""
    pi = PretendPi(tmp_path)
    for program in ("stopped", "not switched on"):
        result, asked = pi.deploy(*words, program=program)
        assert result.returncode == 0 and asked == [], program
        assert "not running" in result.stdout
    result, asked = pi.deploy(*words, program="running")
    assert result.returncode == 0 and asked == ["systemctl restart crab-robot"]
    result, asked = pi.deploy(*words, program="running", fails=1)
    assert result.returncode != 0, "a restart that failed is not reported as done"
    assert "the restart failed" in result.stderr and "own terminal" in result.stderr


@needs_rsync
@pytest.mark.parametrize("words", [(PretendPi.ADDRESS,), ("--restart", PretendPi.ADDRESS)])
def test_an_update_that_loses_the_pi_says_so_instead_of_calling_the_program_stopped(tmp_path, words):
    result, asked = PretendPi(tmp_path).deploy(*words, program="out of reach")
    assert result.returncode == 255 and "connection lost" in result.stderr
    assert "not running" not in result.stdout and asked == []


def test_setup_installs_everything_the_program_and_its_tests_import():
    wanted = set()
    for path in [*(CODE_DIR / "crab").rglob("*.py"), *(CODE_DIR / "tests").glob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                wanted |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                wanted.add(node.module.split(".")[0])
    ours = {"crab"} | {path.stem for path in (CODE_DIR / "tests").glob("*.py")}
    wanted -= set(sys.stdlib_module_names) | ours
    assert {"aiohttp", "pytest", "hypothesis"} <= wanted, "the scan found the imports"
    assert wanted <= set(PACKAGES), f"new import(s) {wanted - set(PACKAGES)}: add the package to setup_pi.sh"
    installed = set(re.findall(r"python3-[a-z0-9]+", SETUP))
    for module in wanted:
        if PACKAGES[module]:
            assert PACKAGES[module] in installed, f"{module} needs {PACKAGES[module]}"
    assert "python3-lgpio" in installed, "gpiozero needs it to reach the pins on a Pi 5"


def test_setup_makes_the_pi_notice_a_lost_ssh_connection_within_seconds():
    # Else a bench command holding the servos goes on for hours after the Wi-Fi has gone.
    settings = dict(re.findall(r"^(ClientAlive\w+) (\d+)$", SETUP, re.M))
    assert "/etc/ssh/sshd_config.d/" in SETUP, "a file of its own there wins over Debian's sshd_config"
    assert 10 <= int(settings["ClientAliveInterval"]) * (int(settings["ClientAliveCountMax"]) + 1) <= 20
    assert SETUP.index("ClientAliveInterval") < SETUP.index("Reboot"), "it counts from the next reboot"


def test_setup_gives_the_user_the_groups_the_program_needs():
    (groups,) = re.findall(r"usermod -aG (\S+) ", SETUP)
    assert set(groups.split(",")) >= {"i2c", "gpio", "input", "video"}     # servo boards, pins, pad, camera
