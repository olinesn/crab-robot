"""Run the robot, or check its parts on the bench.

  python3 -m crab                       run the robot: control loop, game pad, web app
  python3 -m crab --sim                 the same without a robot, to try the app on any computer
  python3 -m crab check                 look for the chips, batteries, sensors, camera and pads. Moves nothing.
  python3 -m crab sense                 show what the switched-on sensors say, twice a second. Moves nothing.
  python3 -m crab release               servos limp and unpowered, now
  python3 -m crab pose assembly         hold the pose the servo horns are fitted in
  python3 -m crab pose calibration      hold every foot on its mark of the kit's calibration sheet
  python3 -m crab pose stand            stand still at the walking height
  python3 -m crab joint RF.femur 20     hold one joint at an angle in degrees; the others stay limp
  python3 -m crab import-calibration point.txt     take over the kit's own calibration file
  python3 -m crab pin                   give the phone app a PIN if it has none, and show it

Add --sim to pose or joint to print the servo angles they would send, without a robot.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import glob
import importlib.util
import logging
import json
import math
import re
import secrets
import select
import signal
import socket
import ssl
import sys
import threading
import time
import tomllib
from pathlib import Path

from . import watchdog
from .controller import Controller
from .hardware import SimHardware
from .hardware.sensors import TITLES, Sensors, as_text
from .intent import is_number
from .model import (CALIBRATION, LOCAL_CONFIG, STOCK_CALIBRATION_POINT, RobotModel,
                    offsets_from_stock_points, save_calibration)

log = logging.getLogger("crab")

COMMANDS = ("run", "check", "sense", "release", "pose", "joint", "import-calibration", "pin")
POSES = ("assembly", "calibration", "stand")
SENSORS_OFF = ("both sensors are switched off. Put enabled = true under [sensors.imu] or [sensors.range] in "
               "local.toml to switch one on")
BUSY_HINT = ("Is the robot program already running? Stop it first:  sudo systemctl stop crab-robot")


def parser():
    p = argparse.ArgumentParser(prog="python3 -m crab", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", nargs="?", default="run", choices=COMMANDS, help=argparse.SUPPRESS)
    p.add_argument("args", nargs="*", help=argparse.SUPPRESS)
    p.add_argument("--sim", action="store_true",
                   help="no robot: a pretend body, and a drawn test card instead of the camera")
    p.add_argument("--config", help="the robot file (default: config/freenove_big_hexapod.toml)")
    p.add_argument("--port", type=int, help="web port (default: [server] port in the robot file)")
    p.add_argument("--host", help="address to listen on (default: every address this computer has)")
    p.add_argument("--pin", help="make the app and the video ask for this PIN")
    p.add_argument("--cert", help="certificate file: serve https instead of http")
    p.add_argument("--key", help="the certificate's key file")
    p.add_argument("--no-camera", action="store_true", help="don't offer video")
    p.add_argument("--no-pad", action="store_true", help="don't look for a game pad on this computer")
    p.add_argument("--sim-volts", type=float, default=7.9, metavar="V",
                   help="with --sim: what the servo cells read (try 6.7 and 6.3)")
    p.add_argument("--sim-tilt", type=_two_angles, metavar="PITCH,ROLL",
                   help="with --sim: a pretend lean in degrees, nose down and right side down (try 3,-2; "
                        "with a minus in front: --sim-tilt=-3,2)")
    p.add_argument("--sim-range", type=_distance, metavar="CM",
                   help="with --sim: a pretend distance ahead (try 43; 400 gives \"no echo\")")
    p.add_argument("--real-sensors", action="store_true",
                   help="with --sim: a pretend body, but the board's own sensors, as switched on in local.toml")
    p.add_argument("--real-camera", action="store_true", help="with --sim: the Pi's camera instead of the test card")
    p.add_argument("--seconds", type=_distance, metavar="S", help="with sense: end after this long (default: Ctrl+C)")
    p.add_argument("--record", nargs="?", const="", metavar="FILE",
                   help="with sense: keep every reading in a file, with the notes you type as it goes")
    p.add_argument("--board-traffic", action="store_true",
                   help="with sense: also send both servo boards \"no signal\" in every update, and count what fails. "
                        "For the bench, with the robot program stopped and switch S2 off")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def _two_angles(text):
    try:
        pitch, roll = (float(v) for v in text.split(","))
    except ValueError:
        pitch = roll = math.nan
    if not (is_number(pitch) and is_number(roll)):
        raise argparse.ArgumentTypeError(f"'{text}' is not two angles: write them as 3,-2")
    return pitch, roll


def _distance(text):
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not is_number(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"'{text}' is not a number above 0")
    return value


def _check_flags(a):
    """These belong to a pretend body. Without --sim they would start the real one, which powers its pins."""
    pretend = [flag for flag, given in (("--sim-tilt", a.sim_tilt), ("--sim-range", a.sim_range)) if given is not None]
    real = [flag for flag, given in (("--real-sensors", a.real_sensors), ("--real-camera", a.real_camera)) if given]
    if (pretend or real) and not a.sim:
        raise ValueError(f"{(pretend + real)[0]} only goes with --sim. Nothing was started.")
    if a.board_traffic and (a.command != "sense" or a.sim):
        raise ValueError("--board-traffic only goes with sense on the robot itself. Nothing was started.")
    if pretend and a.real_sensors:
        raise ValueError(f"{pretend[0]} is a pretend reading, so it can't go with --real-sensors. Nothing was started.")


def main(argv=None):
    a = parser().parse_intermixed_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        _check_flags(a)
        # a calibration being imported replaces the old one, so the old one isn't loaded for it
        model = RobotModel.load(a.config, local=LOCAL_CONFIG,
                                calibration=None if a.command == "import-calibration" else CALIBRATION)
        return {"run": run, "check": check, "sense": sense, "release": release, "pose": pose, "joint": joint,
                "import-calibration": import_calibration, "pin": make_pin}[a.command](a, model)
    except (ValueError, KeyError, FileNotFoundError) as e:
        print(f"crab: {e}", file=sys.stderr)
        return 2


# -------------------------------------------------------------------- run

def run(a, model):
    from .server import Server, serve       # first: without the web library it ends here, with nothing started
    cfg = model.cfg
    if a.sim:
        hw = _pretend_body(a, model)
    else:
        hw = _real_body(model)
        if hw is None:
            return 1
    controller = Controller(model, hw)
    camera = _camera(a, cfg, controller)
    pad = None
    if not a.no_pad:
        if importlib.util.find_spec("evdev"):
            from .gamepad import PadReader
            from .padlink import connect
            pad = PadReader(controller, link_to=connect)
            pad.start()
        else:
            log.info("python3-evdev is not installed here, so a pad paired to this computer is "
                     "not read. A pad paired to the phone still works through the app.")

    stop = threading.Event()
    notify = watchdog.notifier()
    beat = (lambda: notify("WATCHDOG=1")) if notify else None
    loop = threading.Thread(target=controller.run, name="control", kwargs={"stop": stop, "beat": beat})
    pin = a.pin if a.pin is not None else str(cfg["server"].get("pin", ""))
    port = a.port or cfg["server"]["port"]
    code = 0
    with _ended_by(signal.default_int_handler):
        try:
            loop.start()
            tls = None
            if a.cert:
                tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                tls.load_cert_chain(a.cert, a.key)
            asyncio.run(_serve(Server(controller, camera, pad, pin), serve, a.host, port, tls))
        except OSError as e:
            print(f"crab: could not serve on port {port}: {e}", file=sys.stderr)
            code = 1
        finally:
            _catch(signal.SIG_IGN)          # asked once is enough: a second Ctrl+C must not cut this short
            stop.set()
            loop.join(timeout=2.0)
            controller.shutdown(beat=beat)  # sits down first if it was standing
            _let_go(hw)                     # the servos before anything that could hang
            if pad:
                pad.stop()
            if camera:
                _close_camera(camera)
    return code


def _let_go(hw):
    """Servos off, and done with the body. -> False if a servo board could not be told to stop."""
    try:
        hw.close()
    except OSError as e:
        _say_locked(e)
        return False
    return True


def _say_locked(e):
    print(f"crab: a servo board can't be reached ({type(e).__name__}: {e}), so it may still send its last position.\n"
          "      Servo power is off, and stays off after this program has ended. To use the servos again:\n"
          "        1. Switch S2 (LOAD) off.\n"
          "        2. Run  python3 -m crab release  until it says \"Servos released.\"\n"
          "        3. Switch S2 on.\n"
          "      Don't restart the Pi with S2 on: that switches servo power back on.", file=sys.stderr)


def _close_camera(camera):
    """Close it, but don't wait for ever: a camera with a loose cable can hang."""
    closing = threading.Thread(target=camera.close, name="camera-close", daemon=True)
    closing.start()
    closing.join(CAMERA_CLOSE_S)
    if closing.is_alive():
        log.warning("the camera did not close within %g s: leaving it", CAMERA_CLOSE_S)


# Ctrl+C, systemd or kill, and the terminal going away (an ssh connection that dropped). The servos hold their
# last position without the program, so each of these has to end in letting go of them.
ENDINGS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
CAMERA_CLOSE_S = 5.0        # closing a healthy one takes well under a second
LOOK_S = 0.1                # `pose` and `joint` write this often: see write_servos in hardware/pi.py
LOOKS_PER_READING = 5       # ...and read the cells every 0.5 s


def _catch(handler):
    for sig in ENDINGS:
        if sig != signal.SIGHUP or signal.getsignal(sig) != signal.SIG_IGN:     # nohup: told to outlive the terminal
            signal.signal(sig, handler)


@contextlib.contextmanager
def _ended_by(handler):
    before = {sig: signal.getsignal(sig) for sig in ENDINGS}
    _catch(handler)
    try:
        yield
    finally:
        for sig, old in before.items():
            signal.signal(sig, old)


async def _serve(server, serve, host, port, tls):
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    # Not asyncio's own handlers: those go when its loop ends, which is before the robot has sat down.
    _catch(lambda *_: loop.is_closed() or loop.call_soon_threadsafe(stop.set))
    for url in _urls(host, port, tls):
        log.info("the app is at %s", url)
    if server.pin and not tls:
        log.info("a PIN over plain http keeps other people's browsers out; it is not a lock")
    await serve(server, host, port, stop, tls)


def _urls(host, port, tls):
    scheme = "https" if tls else "http"
    tail = "" if port == (443 if tls else 80) else f":{port}"
    if host and host not in ("0.0.0.0", "::"):
        names = [host]
    else:
        names = [socket.gethostname().split(".")[0] + ".local"]
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("192.0.2.1", 9))      # sends nothing: only asks which address would be used
            names.append(s.getsockname()[0])
        except OSError:
            pass
        finally:
            s.close()
    return [f"{scheme}://{name}{tail}" for name in names]


def _real_body(model):
    from .hardware.pi import PiHardware
    try:
        return PiHardware(model)
    except Exception as e:      # no I2C, wrong board, pins in use: say what, don't dump a traceback
        print(f"crab: could not reach the robot's board: {type(e).__name__}: {e}", file=sys.stderr)
        print(f"      Run `python3 -m crab check` to see what is missing. {BUSY_HINT}", file=sys.stderr)
        if isinstance(e, OSError):      # the power pin was ours, and a servo board was not reached
            _say_locked(e)
        return None


def _pretend_body(a, model):
    if a.real_sensors:
        from .hardware.pi import LinuxI2C
        sensors = Sensors(model.sensors, LinuxI2C(model.hardware["i2c_bus"]))
        if not sensors.on:
            log.info(SENSORS_OFF)
        return SimHardware(servo_volts=a.sim_volts, sensors=sensors)
    return SimHardware(servo_volts=a.sim_volts, tilt=a.sim_tilt, range_cm=a.sim_range)


def _camera(a, cfg, controller):
    if a.no_camera:
        return None
    if not a.sim or a.real_camera:
        from .camera import PiCamera
        return PiCamera(cfg["camera"])
    try:
        from .camera import SimCamera
        return SimCamera(cfg["camera"], head=lambda: controller.telemetry().get("head", (0.0, 0.0)))
    except ImportError:
        log.info("Pillow is not installed, so --sim has no test card to show as video")
        return None


# -------------------------------------------------------------------- bench commands

def check(a, model):
    """Report what is connected. Reads only: no servo gets power or a signal."""
    hw = model.hardware
    print(model.name)
    if a.sim:
        print("  --sim: nothing to check")
        return 0
    from .hardware import pi
    device = Path(f"/dev/i2c-{hw['i2c_bus']}")
    if not device.exists():
        print(f"  {device} is missing: I2C is switched off. Turn it on with:\n"
              "      sudo raspi-config nonint do_i2c 0")
        return 1
    try:
        found = pi.probe(model)
    except PermissionError:
        print(f"  no permission to open {device}: add yourself to the i2c group (setup_pi.sh does) "
              "and log in again")
        return 1
    for name, there in found.items():
        print(f"  {'found  ' if there else 'MISSING'}  {name}")
    boards_ok = all(there for name, there in found.items() if "walks without" not in name)
    try:
        speed = int.from_bytes(Path(f"/sys/class/i2c-adapter/i2c-{hw['i2c_bus']}/of_node/clock-frequency")
                               .read_bytes(), "big")
        print(f"  I2C speed {speed // 1000} kHz" + ("" if speed >= 400_000 else
              "  (400 kHz is better: a servo update then takes 3 ms instead of 12; setup_pi.sh sets it)"))
    except (OSError, ValueError):
        pass

    if found.get(f"battery reader 0x{hw['adc_address']:02x}"):
        bus = pi.LinuxI2C(hw["i2c_bus"])
        adc = pi.ADS7830(bus, hw["adc_address"], hw["adc_volts_per_count"])
        for label, channel, is_pi in (("servo cells", model.battery["servo_adc_channel"], False),
                                      ("Pi cells   ", model.battery["pi_adc_channel"], True)):
            volts = adc.read(channel)
            print(f"  {label} {volts:4.1f} V  ({model.battery_state(volts, pi=is_pi)})")
        bus.close()

    with contextlib.closing(pi.LinuxI2C(hw["i2c_bus"])) as bus:
        for line in Sensors(model.sensors, bus).check():
            print(f"  {line}")

    try:
        from picamera2 import Picamera2
        cameras = Picamera2.global_camera_info()
        print("  camera: " + (", ".join(c.get("Model", "?") for c in cameras) if cameras else
                              "none found (check the ribbon cable and which way round it is)"))
    except Exception as e:
        print(f"  camera: could not ask ({type(e).__name__}: {e})")

    if importlib.util.find_spec("evdev"):
        import evdev
        _check_pads(evdev)
    else:
        print("  game pad: python3-evdev is not installed")
    return 0 if boards_ok else 1


def _check_pads(evdev):
    from . import gamepad, padlink
    pads = gamepad.find_pads(evdev)
    print("  game pad: " + (", ".join(dev.name for dev in pads) if pads else "none connected"))
    if not pads and glob.glob("/dev/input/event*") and not evdev.list_devices():
        print("            (no permission to read input devices: add yourself to the input group)")
    for dev in pads:
        answer = padlink.describe(dev)
        if answer:
            print(f"            {answer}")
        dev.close()


def sense(a, model):
    """Show what the sensors say, twice a second, and with --record keep every reading. It reads them as the
    control loop does, 50 times a second, and touches nothing else: no servo board, no other pin. (With
    --board-traffic, both servo boards are told "no signal" as often.)"""
    traffic = None
    if a.sim and not a.real_sensors:
        body = _pretend_body(a, model)
        read, on = body.read_feedback, sorted(body.read_feedback() or ())
        say, trouble, close = as_text, lambda name: None, body.close
        nothing = "--sim has no sensors unless you give it a reading: --sim-tilt 3,-2 or --sim-range 43"
    else:
        from .hardware.pi import LinuxI2C
        bus = LinuxI2C(model.hardware["i2c_bus"])
        sensors = Sensors(model.sensors, bus)
        read, on, say, trouble, nothing = sensors.read, sensors.on, sensors.sense, sensors.trouble, SENSORS_OFF

        def close():
            sensors.close()
            bus.close()
        if a.board_traffic:
            traffic = BoardTraffic(bus, model.hardware["pca9685"], sensors)
            read = traffic.read
            why_not = traffic.why_not()
            if why_not:
                close()
                print(f"crab: {why_not} Nothing was sent.", file=sys.stderr)
                return 1
    if not on:
        close()
        print(f"Nothing to show: {nothing}.")
        return 1
    record = None
    if a.record is not None:
        record = Recording(a.record or time.strftime("sense-%Y%m%d-%H%M%S.json"), {n: model.sensors.get(n) for n in on})
        print("Recording. Type a note (an angle, a distance) and press Enter to put it beside the readings.")
    print("Ctrl+C ends it.")
    with _ended_by(signal.default_int_handler):
        try:
            _sense_until_told(read, on, say, trouble, model.cfg["control"]["rate_hz"], a.seconds, record)
        except KeyboardInterrupt:
            print()
        finally:
            _catch(signal.SIG_IGN)          # a second Ctrl+C must not cost the recording
            close()
            if record:
                print(record.save())
            if traffic:
                print(traffic.result())
    return 0 if traffic is None or traffic.clean else 1


class BoardTraffic:
    """Both kinds of messages on the I2C bus, as in a walk: the servo boards' and then the sensors', in every
    update. The boards only ever hear "no signal", and no pin is claimed. So nothing would keep this from
    making a robot that stands go limp: hence why_not()."""

    def __init__(self, bus, boards, sensors):
        self.bus, self.boards, self.sensors = bus, boards, sensors
        self.updates = self.readings = self.lost = 0
        self.last = None

    def why_not(self):
        """The reason not to start, or None."""
        from .hardware.pi import is_driving
        if "imu" not in self.sensors.on:
            return "--board-traffic is a test of the motion sensor, which is switched off ([sensors.imu] in local.toml)."
        try:
            driving = any([is_driving(self.bus, board) for board in self.boards])
        except OSError as e:
            return f"a servo board doesn't answer ({type(e).__name__}: {e})."
        return ("a servo board is giving a servo its position, so the robot may be standing. Let it sit down, then stop "
                "the program that holds it. If none is running any more: python3 -m crab release lets go of the servos "
                "AT ONCE, and a robot that stands then drops. Put it on a box first.") if driving else None

    def read(self):
        from .hardware.pi import silence
        self.updates += 1
        for board in self.boards:
            try:
                silence(self.bus, board)
            except OSError as e:
                self.lost, self.last = self.lost + 1, e
        felt = self.sensors.read()
        self.readings += felt["imu"] is not None
        return felt

    @property
    def clean(self):
        return self.updates > 0 and self.readings > 0 and self.lost == self.sensors.rests == 0

    def result(self):
        why = f" (the last: {type(self.last).__name__}: {self.last})" if self.last else ""
        return (f"{self.updates} updates: {self.lost} of {len(self.boards) * self.updates} messages to the servo boards "
                f"failed{why}; {self.readings} readings of the motion sensor, {self.sensors.rests} failed reads.")


def _sense_until_told(read, on, say, trouble, rate, seconds, record, clock=time.monotonic, sleep=time.sleep):
    started = due = clock()
    updates = 0
    while seconds is None or updates < seconds * rate:
        felt = read()
        if record:
            record.take(felt, _typed(), clock())
        if updates % max(1, rate // 2) == 0:
            for name in on:
                reading, why = felt[name], trouble(name)
                told = say(name, reading) if reading is not None else "no reading" + (f" ({why})" if why else "")
                print(f"{clock() - started:6.1f} s   {TITLES[name]:<18} {told}")
        updates += 1
        due = max(due + 1.0 / rate, clock())        # one that was held up is not made up for
        sleep(max(0.0, due - clock()))


def _typed():
    """The line typed since the last look, or None. Never waits."""
    try:
        if select.select([sys.stdin], [], [], 0)[0]:
            return sys.stdin.readline().strip() or None
    except (OSError, ValueError):       # no keyboard here
        pass
    return None


class Recording:
    """Every reading of a `sense` run, whole, and the notes typed beside them. Times are in seconds on the
    clock of the readings' own "t"."""

    def __init__(self, path, settings):
        self.path = Path(path)
        try:
            self.path.touch(exist_ok=False)     # found out now, not at the end. And never over an older one
        except OSError as e:
            raise ValueError(f"can't record to {self.path}: {e.strerror}") from e
        self.data = {"settings": settings, "notes": [], "readings": {name: [] for name in settings}}

    def take(self, felt, note, now):
        if note:
            self.data["notes"].append([now, note])
        for name, rows in self.data["readings"].items():
            reading = felt[name]
            if reading is not None and not (rows and rows[-1]["t"] == reading["t"]):    # the same one again
                rows.append(reading)

    def save(self):
        self.path.write_text(json.dumps(self.data, default=str) + "\n")      # str: rather that than lose it all
        counts = ", ".join(f"{len(rows)} of the {TITLES[name]}" for name, rows in self.data["readings"].items())
        return f"Wrote {self.path}: readings {counts}; {len(self.data['notes'])} notes."


def release(a, model):
    if a.sim:
        print("--sim: nothing to release")
        return 0
    from .hardware.pi import PiHardware
    try:
        PiHardware(model).close()       # starting it cuts power and sends "no signal" to every servo
    except OSError as e:                # power is off, but a board was not reached
        _say_locked(e)
        return 1
    except Exception as e:
        print(f"crab: could not release the servos: {type(e).__name__}: {e}\n      {BUSY_HINT}\n"
              "      (while it runs, STOP in the app or B on the pad does this)", file=sys.stderr)
        return 1
    print("Servos released.")
    return 0


def pose(a, model):
    if len(a.args) != 1 or a.args[0] not in POSES:
        raise ValueError(f"pose needs one of: {', '.join(POSES)}")
    name = a.args[0]
    if name == "assembly":
        return _hold(a, model, model.assembly_servos(),
                     "Assembly pose: every leg straight out and level, knees bent 10 degrees, head ahead.\n"
                     "Calibration offsets are not applied.")
    angles, fits = dict(model.head_servos(0.0, 0.0)), True
    for leg in model.legs:
        if name == "calibration":
            foot = leg.to_body(STOCK_CALIBRATION_POINT)
        else:
            foot = (*model.rest_xy(leg), -model.stance["height_mm"])
        servos, ok = model.leg_servos(leg, foot)
        angles.update(servos)
        fits = fits and ok
    if not fits:
        print("Warning: a joint limit cut this pose short (see [limits] in the robot file).")
    title = ("Calibration pose: each foot 140 mm out from its hip and level with it. On the kit's\n"
             "printed calibration sheet every foot tip should sit on its mark."
             if name == "calibration" else
             f"Standing pose: hips {model.stance['height_mm']} mm above the feet. Legs go straight "
             "there, so hold the robot\nor rest it on a box with its feet in the air.")
    return _hold(a, model, angles, title)


def joint(a, model):
    joints = {j.name.lower(): j for j in model.joints()}
    if len(a.args) != 2 or a.args[0].lower() not in joints:
        raise ValueError("joint needs a name and an angle, for example: joint RF.femur 20\n"
                         f"      names: {', '.join(j.name for j in model.joints())}")
    j = joints[a.args[0].lower()]
    try:
        degrees = float(a.args[1])
    except ValueError:
        degrees = math.nan
    if not math.isfinite(degrees):
        raise ValueError(f"'{a.args[1]}' is not an angle. Give it in degrees, for example: joint RF.femur 20")
    servo, cut = j.servo_deg(math.radians(degrees), model.offsets.get(j.name, 0.0))
    title = f"{j.name} to {degrees:g} degrees. Every other servo stays limp."
    if cut:
        title += f"\nLimited: this joint's range is {j.min_deg:g} to {j.max_deg:g} degrees."
    return _hold(a, model, {j.channel: servo}, title)


def _hold(a, model, angles, title):
    """Send these servo angles and keep them there until Ctrl+C."""
    names = {j.channel: j.name for j in model.joints()}
    print(title)
    for channel, angle in angles.items():
        print(f"  {names[channel]:<10} channel {channel:>2}   servo angle {angle:6.1f}")
    if a.sim:
        return 0
    hw = _real_body(model)
    if hw is None:
        return 1
    failed = None
    with _ended_by(signal.default_int_handler):
        try:
            code = _hold_until_told(hw, model, angles)
        except KeyboardInterrupt:
            print()
            code = 0
        except (OSError, RuntimeError) as e:    # a board or the bus stopped answering, or a board reset itself
            failed = e
            code = 1
        finally:
            _catch(signal.SIG_IGN)          # a second Ctrl+C must not cut letting go short
            if not _let_go(hw):
                code = 1
    if failed:
        what = (f"the servo boards stopped answering ({type(failed).__name__}: {failed})"
                if isinstance(failed, OSError) else failed)
        print(f"crab: not holding any more: {what}\n      Servo power is off.", file=sys.stderr)
    return code


def _hold_until_told(hw, model, angles):
    enforce, warn_s = model.battery["enforce"], model.battery["unread_warn_s"]
    average = state = None
    volts = hw.read_battery()
    waited = 0.0
    while volts is None and waited < warn_s:        # one missed reading is no reason not to move
        time.sleep(0.1)
        waited += 0.1
        volts = hw.read_battery()
    if volts is None and enforce:
        print("Not moving: can't read the cells' voltage, so nothing would notice them running flat.\n"
              "`python3 -m crab check` says whether the battery reader answers.")
        return 1
    if volts is None:
        print("Can't read the cells' voltage, so nothing warns you when they run low.")
    else:
        average = volts[0]
        state = model.battery_state(average)
        print(f"Servo cells {volts[0]:.1f} V ({state}), Pi cells {volts[1]:.1f} V.")
        if enforce and state in ("flat", "absent"):
            print("Not moving: the servo cells are flat." if state == "flat" else
                  "Not moving: the servo cells read as missing. Is their holder plugged in?")
            return 1
    print("This can't see switch S2 (LOAD): it has to be on already. If it is off, now or later, press Ctrl+C\n"
          "before you switch it on. Otherwise every servo jumps to its place at once.")
    hw.set_servo_power(True)
    sent = {}
    for channel, angle in angles.items():       # one more servo at a time: spreads the current surge
        sent[channel] = angle
        hw.write_servos(sent)
        time.sleep(0.05)
    print("Holding. Ctrl+C lets go.")
    told, unread_s = volts is None, 0.0
    while True:
        for _ in range(LOOKS_PER_READING):
            time.sleep(LOOK_S)
            hw.write_servos(sent)
        volts = hw.read_battery()
        if volts is not None and model.battery_state(volts[0]) != "absent":
            if told:
                print("The cells can be read again.")
            told, unread_s = False, 0.0
            if enforce:                             # averaged as the robot program does: one dip is no alarm
                average += min(1.0, 0.5 / model.battery["smooth_s"]) * (volts[0] - average)
                now = model.battery_state(average)
                if now == "low" and state == "ok":
                    print(f"The servo cells are getting low ({average:.1f} V).")
                    state = now
                elif now == "flat" and state != "flat":
                    print(f"The servo cells are flat ({average:.1f} V). Still holding, so support the robot, "
                          "press Ctrl+C and charge them.")
                    state = now
            continue
        unread_s += 0.5
        if unread_s >= warn_s and not told:         # only a warning, as above: letting go could drop the robot
            print("Can't read the cells' voltage any more, so nothing warns you when they run low. "
                  "Still holding. Ctrl+C lets go.")
            told = True


def make_pin(a, model):
    """Give the phone app a PIN if this robot has none, in its own settings file, and show it.
    setup_pi.sh runs this, so a robot fresh from setup is not open to everyone on the Wi-Fi."""
    local = Path(LOCAL_CONFIG)
    text = local.read_text() if local.exists() else ""
    mine = tomllib.loads(text)                      # what this robot's own file says, before the robot file
    current = str(model.cfg["server"].get("pin", ""))
    if current:
        print(f"The app's PIN is {current}")
        return 0
    if "pin" in mine.get("server", {}):             # the owner wrote pin = "": leave that choice alone
        print(f'{local} says pin = "", so the app is open to anyone on the same network.\n'
              "To change that, put a PIN between the quotes.")
        return 0
    pin = f"{secrets.randbelow(10 ** 6):06d}"
    line = f'pin = "{pin}"'
    if "server" in mine:                            # a [server] table is there: the line goes under its heading
        changed, places = re.subn(r"^(\[server\][^\n]*)$", lambda m: f"{m.group(1)}\n{line}", text,
                                  count=1, flags=re.MULTILINE)
    else:
        gap = "" if not text else "\n" if text.endswith("\n") else "\n\n"
        changed, places = f"{text}{gap}[server]\n{line}\n", 1
    try:
        fits = places == 1 and tomllib.loads(changed)["server"]["pin"] == pin
    except (tomllib.TOMLDecodeError, KeyError, TypeError):
        fits = False
    if not fits:                                    # never leave the robot's settings half-edited
        print(f"crab: could not add a PIN to {local} by itself. Add this line under [server]:\n      {line}",
              file=sys.stderr)
        return 1
    local.write_text(changed)
    print(f"The app's PIN is {pin}   (kept in {local}; change it there)")
    return 0


def import_calibration(a, model):
    if len(a.args) != 1:
        raise ValueError("import-calibration needs the path of the kit's point.txt "
                         "(Code/Server/point.txt in Freenove's folder)")
    source = Path(a.args[0])
    offsets = offsets_from_stock_points(model, source.read_text())
    save_calibration(offsets, CALIBRATION, source=str(source))
    print(f"Wrote {CALIBRATION}. Joint offsets in degrees:")
    for leg in model.legs:
        print("  " + "   ".join(f"{j.name} {offsets[j.name]:+6.2f}" for j in leg.joints))
    print("Check it: `python3 -m crab pose calibration` should put every foot on its mark.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
