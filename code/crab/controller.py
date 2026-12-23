"""The one part of the software that moves servos.

It runs 50 times a second. Each tick it takes the Intent of whoever is driving, lets the
gait work out the feet, solves the joints and writes the servo angles. Input devices and the
web server never touch the hardware: they call submit() and command() from their own threads.

Modes:
  off           servos unpowered and limp. Where it starts; where STOP and a flat battery put it.
  standing_up   the legs get their signal one after another, then the body rises
  active        standing or walking
  sitting_down  feet go back to their rest spots, the body lowers, then off

What it does without being asked, to keep the robot and its cells safe:
  - the driver goes silent (Wi-Fi drop, pad out of range): walking stops within deadman_s
  - nobody asks for anything for idle_sit_s: it sits down and relaxes the servos
  - the servo cells run low: it warns; lower still, it sits down and refuses to stand
  - the cells can't be read: it warns and refuses to stand; if that lasts, it sits down
  - anything in the control loop goes wrong: servos off, and the fault is shown in the app

What the robot's own sensors say (tilt, distance ahead) goes to the screen and does none of this.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque

from .gait import Gait
from .intent import IntentMux, is_number

log = logging.getLogger("crab.controller")

OFF, STANDING_UP, ACTIVE, SITTING_DOWN = "off", "standing_up", "active", "sitting_down"

ENGAGE_STEP_S = 0.08       # legs get their signal this far apart, to spread the current surge
SETTLE_S = 0.25            # pause between the last leg waking and the body rising
RISE_S = 1.5               # time to rise from the belly to standing
LOWER_S = 1.2              # time to lower back down
SIT_SETTLE_MAX_S = 4.0     # longest wait for the feet to reach their rest spots before lowering
HEIGHT_MM_S = 40.0         # how fast the body height changes when asked
TELEMETRY_EVERY = 5        # ticks between state snapshots (10 a second at 50 Hz)
BATTERY_EVERY_S = 0.5
FOLLOW_DEADBAND = math.radians(15)   # in camera mode the body turns once the head is this far round
FOLLOW_FULL = math.radians(45)       # ...and turns at full rate this far beyond that
ENGAGE_ORDER = (0, 3, 1, 4, 2, 5)    # opposite corners first
TILT_STALE_S = 0.5         # a tilt is shown for this long after the last good reading
ONE_G = 9.81               # m/s2
PULL_OFF_BY = 0.25         # an average pull this share away from 1 g is no tilt: shaken, dropped or misread. A
                           # starting value: the bench may change it once the robot walks
MOST_KEPT = 1000           # readings kept for the screen, whatever the settings say
LOOP_LINE_S = 60.0         # with time_loop: one line in the log this often
LATE_S = 0.005             # ...in which an update that started later than this counts as late


class Controller:
    def __init__(self, model, hw):
        self.model, self.hw = model, hw
        self.mux = IntentMux(model.safety["deadman_s"])
        self.gait = Gait([model.rest_xy(leg) for leg in model.legs],
                         [leg.name for leg in model.legs], model.gait)
        self.mode = OFF
        self.height = model.stance["rest_height_mm"]     # hips above the floor right now
        self.stand_height = model.stance["height_mm"]    # ...and where they should be when standing
        self.pan = self.tilt = 0.0                       # where the head is told to point, radians
        self.pan_goal = self.tilt_goal = 0.0
        self.camera_mode = False     # walk where the camera looks, and turn the body to follow it
        self.odom = [0.0, 0.0, 0.0]  # x, y (mm) and heading (rad) walked since start, by dead reckoning
        self.volts = None            # (servo set, Pi set), smoothed; None = not read yet. While `unread`: the
                                     # last that was known
        self.unread = False          # True once they have gone unread for long enough to warn
        self.fault = None
        self.fits = True             # False while a foot is out of reach or a joint is at a limit

        self._lock = threading.Lock()
        self._commands = deque()
        self._events = deque(maxlen=12)
        self._event_seq = 0
        self._last = None
        self._ticks = 0
        self._mode_t = 0.0
        self._lower_t = None
        self._lower_from = 0.0
        self._last_asked = 0.0
        self._battery_next = 0.0
        self._unread_since = None    # when the first of the reads now failing failed
        self._reading_before = None  # the latest reading as it came, before averaging
        self._beep_until = 0.0
        self._buzzing = False
        self.feedback = None         # what the body last felt, as read_feedback() gave it (hardware/__init__.py).
                                     # Only the screen uses it
        self._leans = deque(maxlen=MOST_KEPT)       # (when, accel): the last half second, for the screen's tilt
        self._echoes = deque(maxlen=MOST_KEPT)      # (when, cm or None for no echo): the last second
        self._newest = {}            # sensor -> "t" of its newest reading, to tell a new one from the same again
        self._sense_mistakes = set() # the kinds of mistake already logged
        self._times = None           # a LoopTimes while run() is timing itself
        self._telemetry = self._snapshot(0.0, None)      # whole from the start: a phone may ask at once
        self.hw.release()

    # ---------------------------------------------------------------- called from other threads

    def submit(self, source, intent, now):
        """A device says what its driver wants. Safe to call from any thread."""
        with self._lock:
            self.mux.submit(source, intent, now)

    def drop(self, source):
        """A device went away."""
        with self._lock:
            self.mux.drop(source)

    def command(self, name, value=None):
        """A button was pressed: "stand", "sit", "toggle", "stop", "speed", "height", "gait",
        "camera_mode", "center", "beep". Safe to call from any thread; runs on the next tick."""
        self._commands.append((name, value))

    def telemetry(self):
        """The latest state snapshot, as a dict ready for JSON."""
        return self._telemetry

    def describe(self):
        """What a display needs to know once: the robot's name and shape."""
        return {"name": self.model.name,
                "legs": [{"name": leg.name, "mount": [round(v, 1) for v in leg.mount],
                          "rest": [round(v, 1) for v in self.model.rest_xy(leg)]}
                         for leg in self.model.legs],
                "gaits": list(self.gait.patterns), "speeds": len(self.model.gait["swing_s"]),
                "pad_quiet_s": self.model.safety.get("pad_quiet_s", 0.0)}

    # ---------------------------------------------------------------- the loop

    def run(self, stop, clock=time.monotonic, sleep=time.sleep, beat=None):
        """Tick at the control rate until stop (a threading.Event) is set.

        beat, if given, is called twice a second for as long as the loop is alive: the
        systemd watchdog listens for it (see watchdog.py).
        """
        rate = self.model.cfg["control"]["rate_hz"]
        period = 1.0 / rate
        due = planned = clock()
        times = self._times = LoopTimes(self.hw, clock) if self.model.cfg["control"].get("time_loop") else None
        loops = 0
        while not stop.is_set():
            began = clock()
            try:
                self.tick(began)
                if times:
                    times.update(began, began - planned)
            except Exception as e:      # never leave servos driven by a loop that has broken
                if self._fail(repr(e)):
                    log.exception("control loop fault")
            loops += 1
            if beat and loops % max(1, rate // 2) == 0:
                beat()
            due += period
            planned = due
            late = clock() - due
            if late > 5 * period:
                due = clock()           # fell far behind: don't sprint to catch up
            elif late < 0:
                sleep(-late)
        if times:
            times.line()
            self._times = None

    def tick(self, now):
        """One control step. `now` is a clock in seconds; tests pass their own."""
        dt = 0.0 if self._last is None else min(max(now - self._last, 0.0), 0.1)
        self._last = now
        bad_writes = getattr(self.hw, "bad_writes", 0)
        while self._commands:
            self._do(*self._commands.popleft(), now)
        with self._lock:
            intent, driver = self.mux.current(now)
        if intent.active or self._ticks == 0:
            self._last_asked = now
        self._watch_battery(now)

        if self.mode == STANDING_UP:
            self._standing_up(now)
        elif self.mode == ACTIVE:
            self._active(now, dt, intent)
        elif self.mode == SITTING_DOWN:
            self._sitting_down(now, dt)

        # Last, when every servo has its angle. And not after a servo message that failed: a bus in trouble
        # gets no more traffic, and nothing may hold up the rule that cuts servo power.
        if getattr(self.hw, "bad_writes", 0) == bad_writes:
            if self._times:
                self._times.sensors(self._feel, now)
            else:
                self._feel(now)

        self._ticks += 1
        if self._ticks % TELEMETRY_EVERY == 1:
            self._telemetry = self._snapshot(now, driver)

    def shutdown(self, clock=time.monotonic, sleep=time.sleep, limit_s=8.0, beat=None):
        """Sit down if standing, then let go of the servos. Call after run() has stopped.

        beat: as for run(). Sitting down takes seconds, and the watchdog must keep hearing
        from the program meanwhile. Never raises: the program is on its way out.
        """
        if self.mode in (ACTIVE, STANDING_UP):
            self.command("sit")
            end = clock() + limit_s
            rate = self.model.cfg["control"]["rate_hz"]
            loops = 0
            while self.mode != OFF and clock() < end:
                try:
                    self.tick(clock())
                except Exception as e:      # the body stopped answering: let go instead
                    if self._fail(repr(e)):
                        log.exception("fault while sitting down")
                    break
                loops += 1
                if beat and loops % max(1, rate // 2) == 0:
                    beat()
                sleep(1.0 / rate)
        try:
            self._release()
        except Exception:
            log.exception("could not release the servos")
            self.mode = OFF

    # ---------------------------------------------------------------- modes

    def _enter(self, mode, now):
        self.mode, self._mode_t = mode, now

    def _standing_up(self, now):
        t = now - self._mode_t
        n = len(self.model.legs)
        awake = min(n, int(t / ENGAGE_STEP_S) + 1)
        rise = (t - n * ENGAGE_STEP_S - SETTLE_S) / RISE_S
        rest = self.model.stance["rest_height_mm"]
        self.height = rest + (self.stand_height - rest) * _smooth(rise)
        self._write(ENGAGE_ORDER[:awake] if n == len(ENGAGE_ORDER) else range(awake), head=awake == n)
        if rise >= 1.0:
            self._enter(ACTIVE, now)
            self._last_asked = now
            self._event("stood")

    def _active(self, now, dt, intent):
        self._move_head(dt, intent)
        forward, left, turn = intent.forward, intent.left, intent.turn
        size = math.hypot(forward, left)
        if size > 1.0:
            forward, left = forward / size, left / size
        if self.camera_mode:
            # "forward" means where the camera looks, and the body turns to face that way too
            c, s = math.cos(self.pan), math.sin(self.pan)
            forward, left = c * forward - s * left, s * forward + c * left
            beyond = math.copysign(max(0.0, abs(self.pan) - FOLLOW_DEADBAND), self.pan)
            turn = max(-1.0, min(1.0, turn + beyond / FOLLOW_FULL))
        vx, vy, wz = self.gait.step(dt, forward * self.gait.top_speed, left * self.gait.top_speed,
                                    turn * self.gait.top_turn)
        if self.camera_mode:
            # the body turned under the head: turn the head back so the camera keeps its view
            self.pan -= wz * dt
            self.pan_goal -= wz * dt
        heading = self.odom[2]
        self.odom[0] += (vx * math.cos(heading) - vy * math.sin(heading)) * dt
        self.odom[1] += (vx * math.sin(heading) + vy * math.cos(heading)) * dt
        self.odom[2] += wz * dt
        step = HEIGHT_MM_S * dt
        self.height += max(-step, min(step, self.stand_height - self.height))
        self._write(range(len(self.model.legs)), head=True)
        if now - self._last_asked > self.model.safety["idle_sit_s"]:
            self._event("idle")
            self._begin_sit(now)

    def _sitting_down(self, now, dt):
        if self._lower_t is None:
            self.gait.step(dt, 0.0, 0.0, 0.0)           # first bring the feet home
            if self.gait.idle or now - self._mode_t > SIT_SETTLE_MAX_S:
                self._lower_t, self._lower_from = now, self.height
        else:
            u = (now - self._lower_t) / LOWER_S
            rest = self.model.stance["rest_height_mm"]
            self.height = self._lower_from + (rest - self._lower_from) * _smooth(u)
            if u >= 1.0:
                self._release()
                self._event("sat")
                return
        self._write(range(len(self.model.legs)), head=True)

    def _begin_stand(self, now):
        if self.mode != OFF:
            return
        if self.model.battery["enforce"] and self.unread:
            self._event("battery_unread")
            return
        if self.model.battery["enforce"] and self.volts is not None:
            state = self._grades(self.volts)[0]
            if state in ("flat", "absent"):
                self._event("battery_flat" if state == "flat" else "servo_power_off")
                return
        self.fault = None
        self.gait.reset()
        self.height = self.model.stance["rest_height_mm"]
        self.pan = self.tilt = self.pan_goal = self.tilt_goal = 0.0
        self.hw.set_servo_power(True)
        self._enter(STANDING_UP, now)

    def _begin_sit(self, now):
        if self.mode in (ACTIVE, STANDING_UP):
            self._lower_t = None
            self._enter(SITTING_DOWN, now)

    def _release(self):
        """Servos limp and unpowered, at once."""
        self.hw.release()
        self.mode = OFF

    def _fail(self, what):
        """Something broke: servos off, and say so. -> True if this is news (a fault that
        comes back every tick is reported once, not fifty times a second)."""
        fresh = self.fault != what
        self.fault = what
        try:
            self._release()
        except Exception:
            if fresh:
                log.exception("could not release the servos")
            self.mode = OFF
        if fresh:
            self._event("fault")
        self._telemetry = self._snapshot(self._last or 0.0, None)
        return fresh

    # ---------------------------------------------------------------- head and servos

    def _move_head(self, dt, intent):
        rate = math.radians(self.model.head["stick_rate_deg_s"])
        if intent.pan_to is not None:
            self.pan_goal = intent.pan_to
        else:
            self.pan_goal += intent.pan * rate * dt
        if intent.tilt_to is not None:
            self.tilt_goal = intent.tilt_to
        else:
            self.tilt_goal += intent.tilt * rate * dt
        pan, tilt = self.model.pan, self.model.tilt
        self.pan_goal = _clamp(self.pan_goal, math.radians(pan.min_deg), math.radians(pan.max_deg))
        self.tilt_goal = _clamp(self.tilt_goal, math.radians(tilt.min_deg), math.radians(tilt.max_deg))
        most = math.radians(self.model.head["slew_deg_s"]) * dt
        self.pan += _clamp(self.pan_goal - self.pan, -most, most)
        self.tilt += _clamp(self.tilt_goal - self.tilt, -most, most)

    def _write(self, legs, head):
        """Solve the joints for the listed legs and send every awake servo its angle."""
        angles, fits = {}, True
        for i in legs:
            leg, foot = self.model.legs[i], self.gait.feet[i]
            servos, ok = self.model.leg_servos(leg, (foot.x, foot.y, foot.lift - self.height))
            angles.update(servos)
            fits = fits and ok
        if head:
            angles.update(self.model.head_servos(self.pan, self.tilt))
        self.fits = fits
        self.hw.write_servos(angles)

    # ---------------------------------------------------------------- buttons

    def _do(self, name, value, now):
        stance = self.model.stance
        if name == "stand":
            self._begin_stand(now)
        elif name == "sit":
            self._begin_sit(now)
        elif name == "toggle":
            self._begin_stand(now) if self.mode == OFF else self._begin_sit(now)
        elif name == "stop":
            self._release()
            self._event("stopped")
        elif name == "speed":
            self.gait.set_speed(_stepped(value, self.gait.speed, 1))
        elif name == "height":
            want = _stepped(value, self.stand_height, stance["height_step_mm"])
            self.stand_height = _clamp(want, stance["height_min_mm"], stance["height_max_mm"])
        elif name == "gait":
            names = list(self.gait.patterns)
            if value == "next":
                value = names[(names.index(self.gait.pattern_name) + 1) % len(names)]
            if value in names:
                self.gait.set_pattern(value)
        elif name == "camera_mode":
            self.camera_mode = (not self.camera_mode) if value == "toggle" else bool(value)
        elif name == "center":
            self.pan_goal = self.tilt_goal = 0.0
        elif name == "beep":
            self._beep_until = now + 0.15
        self._last_asked = now

    # ---------------------------------------------------------------- battery

    def _grades(self, volts):
        """How the servo pair and the Pi's pair are doing at these two voltages."""
        return self.model.battery_state(volts[0]), self.model.battery_state(volts[1], pi=True)

    def _watch_battery(self, now):
        b = self.model.battery
        if now >= self._battery_next:
            self._battery_next = now + BATTERY_EVERY_S
            reading = self.hw.read_battery()
            if reading is not None and self.mode != OFF and self._grades(reading)[0] == "absent":
                # The servos of a robot that is up have cells. So this reading is wrong, or they came
                # unplugged: either way it says nothing about how full they are. (It can't be switch S2:
                # the reader sits ahead of it.)
                reading = None
            if reading is None:
                self._no_reading(now)
            else:
                self._new_reading(now, tuple(reading))
        # The buzzer: a short beep every 15 s when a set is low or can't be read, a long one every
        # 2 s when flat.
        buzz = now < self._beep_until or (self.unread and now % 15.0 < 0.1)
        if self.volts is not None and not self.unread and b["enforce"]:
            grades = self._grades(self.volts)
            if "flat" in grades:
                buzz = buzz or now % 2.0 < 0.3
            elif "low" in grades:
                buzz = buzz or now % 15.0 < 0.1
        if buzz != self._buzzing:
            self._buzzing = buzz
            self.hw.buzzer(buzz)

    def _new_reading(self, now, reading):
        before = None if self.volts is None or self.unread else self._grades(self.volts)[0]
        # After a gap: a robot that is up still has the cells it had before it. One that is resting
        # may have been given others.
        fresh = self.volts is None or (self.unread and self.mode == OFF)
        self.volts = reading if fresh else self._averaged(reading)
        self._reading_before = reading
        self._unread_since, self.unread = None, False
        if self.model.battery["enforce"]:
            servo = self._grades(self.volts)[0]
            if servo != before and servo == "low":
                self._event("battery_low")
            if servo != before and servo == "flat":
                self._event("battery_flat")
            if servo == "flat" and self.mode in (ACTIVE, STANDING_UP):
                self._begin_sit(now)

    def _averaged(self, reading):
        """This reading worked into the average, because eighteen servos pulling hard can drag it down
        by a volt or two for a moment without the cells being flat. A pair that was switched on or off,
        or taken out, is not averaged but taken as read, once two readings in a row say so: one alone
        may be such a dip, and would put a single low reading in the average's place."""
        a = min(1.0, BATTERY_EVERY_S / self.model.battery["smooth_s"])
        gone, gone_before, was_gone = ([state == "absent" for state in self._grades(volts)]
                                       for volts in (reading, self._reading_before, self.volts))
        return tuple(v + a * (r - v) if g == w else r if g == g_before else v
                     for v, r, g, g_before, w in zip(self.volts, reading, gone, gone_before, was_gone))

    def _no_reading(self, now):
        """The battery reader gave nothing, or nothing to go by. Nobody would notice these cells running
        flat, so this may not go on for long. The last reading counts until then: one missed read
        changes nothing."""
        b = self.model.battery
        if self._unread_since is None:
            self._unread_since = now
        missing = now - self._unread_since
        if missing >= b["unread_warn_s"] and not self.unread:
            self.unread = True
            self._beep_until = now + 0.3
            self._event("battery_unread")
        if missing >= b["unread_sit_s"] and b["enforce"] and self.mode in (ACTIVE, STANDING_UP):
            self._event("battery_lost")
            self._begin_sit(now)

    # ---------------------------------------------------------------- what the robot feels (screen only)

    def _feel(self, now):
        """Take in what the body feels. Never raises: a mistake in here or in a sensor's code must not
        reach the rule "any error inside the control loop: servo power off"."""
        try:
            felt = self.hw.read_feedback()
            self.feedback = None if felt is None else dict(felt)
        except Exception as e:
            self.feedback = self.feedback and dict.fromkeys(self.feedback)      # the same sensors, no readings
            self._sense_mistake(e)
        if self.feedback is None:
            return
        for name, keep in (("imu", self._keep_lean), ("range", self._keep_echo)):
            reading = self.feedback.get(name)
            try:
                if reading is not None and reading["t"] != self._newest.get(name):
                    keep(now, reading)
                    self._newest[name] = reading["t"]
            except Exception as e:
                self.feedback[name] = None
                self._sense_mistake(e)

    def _keep_lean(self, now, reading):
        x, y, z = reading["accel"]
        self._leans.append((now, _numbers((x, y, z))))

    def _keep_echo(self, now, reading):
        self._echoes.append((now, _numbers([reading["cm"]])[0] if reading["state"] == "ok" else None))

    def _sense(self, now):
        """The state message's `sense`: None with every sensor off, else the tilt and the distance."""
        out = {}
        for name, key, shown in (("imu", "tilt", self._tilt_shown), ("range", "range", self._range_shown)):
            if self.feedback and name in self.feedback:
                try:
                    out[key] = shown(now, self.model.sensors.get(name, {}))
                except Exception as e:          # a setting that makes no sense, say
                    out[key] = None
                    self._sense_mistake(e)
        return out or None

    def _tilt_shown(self, now, settings):
        """[pitch, roll] in degrees, + = nose down, + = right side down, on the average of the newest
        readings. None without a fresh one, or when the pull is not the earth's alone."""
        leans = self._leans
        if not leans or now - leans[-1][0] >= TILT_STALE_S:
            return None
        while leans[-1][0] - leans[0][0] > settings.get("show_smooth_s", 0.5):
            leans.popleft()
        x, y, z = (sum(pull[i] for _, pull in leans) / len(leans) for i in range(3))
        if abs(math.hypot(x, y, z) / ONE_G - 1.0) > PULL_OFF_BY:
            return None
        level_pitch, level_roll = settings.get("level_deg", (0.0, 0.0))
        pitch = math.degrees(math.atan2(-x, math.hypot(y, z))) - level_pitch
        roll = (math.degrees(math.atan2(y, z)) - level_roll + 180.0) % 360.0 - 180.0
        return [round(v, 1) + 0.0 for v in _numbers((pitch, roll))]         # + 0.0: never "-0.0"

    def _range_shown(self, now, settings):
        """["ok", cm]: the nearest thing heard in the last second. ["no_echo", how far it hears] if
        nothing was. None if there was no answer at all."""
        echoes = self._echoes
        while echoes and now - echoes[0][0] >= settings.get("show_nearest_s", 1.0):
            echoes.popleft()
        if not echoes:
            return None
        heard = [cm for _, cm in echoes if cm is not None]
        return ["ok", round(min(heard), 1)] if heard else ["no_echo", *_numbers([settings.get("max_cm", 300)])]

    def _sense_mistake(self, e):
        """Log it, each kind once: the same mistake can come back fifty times a second."""
        if type(e) not in self._sense_mistakes:
            self._sense_mistakes.add(type(e))
            log.warning("a mistake in the sensor code: no reading, and the walk goes on", exc_info=e)

    # ---------------------------------------------------------------- reporting

    def _event(self, name):
        """Something a driver should feel or hear about: pads rumble and phones buzz on these."""
        self._event_seq += 1
        self._events.append([self._event_seq, name])
        log.info("event: %s", name)

    def _snapshot(self, now, driver):
        g = self.gait
        battery = None
        if self.volts is not None and not self.unread:
            servo_state, pi_state = self._grades(self.volts)
            battery = {"servo": round(self.volts[0], 2), "pi": round(self.volts[1], 2),
                       "servo_state": servo_state, "pi_state": pi_state}
        return {
            "t": "state", "time": round(now, 3), "mode": self.mode, "driver": driver,
            "speed": g.speed, "gait": g.pattern_name, "camera_mode": self.camera_mode,
            "height": round(self.height, 1), "stand_height": self.stand_height,
            "walk": [round(g.twist[0] * g.held_back, 1), round(g.twist[1] * g.held_back, 1),
                     round(math.degrees(g.twist[2] * g.held_back), 1)],     # mm/s, mm/s, deg/s
            "top": [round(g.top_speed), round(math.degrees(g.top_turn))],
            "head": [round(math.degrees(self.pan), 1), round(math.degrees(self.tilt), 1)],
            "feet": [[round(f.x, 1), round(f.y, 1), round(f.lift, 1), f.down] for f in g.feet],
            "odom": [round(self.odom[0]), round(self.odom[1]), round(math.degrees(self.odom[2]), 1)],
            "battery": battery,
            # None while the cells can be read; else what the robot does about it: "warn", or also "sit"
            "unread": None if not self.unread else "sit" if self.model.battery["enforce"] else "warn",
            "fits": self.fits, "fault": self.fault,
            "sense": self._sense(now),
            "events": list(self._events),
        }


class LoopTimes:
    """How long the control loop's updates take and how late they start, as one line in the log a minute.
    For the bench: [control] time_loop in the robot file switches it on."""

    def __init__(self, hw, clock):
        self.hw, self.clock = hw, clock
        self._afresh(clock())

    def _afresh(self, now):
        self._since = now
        self._work, self._sensors, self._late = [], [], 0
        self._bad_writes, self._rests = self._counts()

    def _counts(self):
        return getattr(self.hw, "bad_writes", 0), getattr(self.hw, "sensor_rests", 0)

    def sensors(self, feel, now):
        """Do the update's sensor part, and note how long it took."""
        began = self.clock()
        feel(now)
        self._sensors.append(self.clock() - began)

    def update(self, began, late_by):
        """One update has just ended: it began then, this much later than planned."""
        now = self.clock()
        self._work.append(now - began)
        self._late += late_by > LATE_S
        if now - self._since >= LOOP_LINE_S:
            self.line()

    def line(self):
        """Log what was timed since the last line, and start again."""
        now = self.clock()
        if self._work:
            bad_writes, rests = (n - before for n, before in zip(self._counts(), (self._bad_writes, self._rests)))
            log.info("loop: %d updates in %.0f s, work %s, %d started over %.0f ms late, sensors %s, "
                     "%d sensor rests, %d failed servo messages", len(self._work), now - self._since,
                     _mean_and_most(self._work), self._late, 1000 * LATE_S, _mean_and_most(self._sensors), rests, bad_writes)
        self._afresh(now)


def _numbers(values):
    """These values, if each is a number to calculate with. A NaN in the state message would make the whole
    message unreadable to the app, STOP button and all."""
    if not all(map(is_number, values)):
        raise ValueError(f"not numbers: {values}")
    return values


def _mean_and_most(times):
    if not times:
        return "none"
    return f"{1000 * sum(times) / len(times):.2f} ms on average and {1000 * max(times):.2f} ms at most"


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _smooth(u):
    """0 to 1 with a gentle start and finish."""
    u = _clamp(u, 0.0, 1.0)
    return u * u * (3 - 2 * u)


def _stepped(value, current, step):
    """A setting sent as "up", "down" or a number -> the new value."""
    if value == "up":
        return current + step
    if value == "down":
        return current - step
    return value if is_number(value) else current
