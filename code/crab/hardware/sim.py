"""A stand-in for the robot: it remembers what the servos were told and nothing else.

No physics. It lets the whole stack (walking, app, pad) run on a desk or a Mac, and lets the
tests read back exactly what a real robot's servos would have been sent.

It has no sensors unless it is given pretend readings (a tilt, a distance) or the board's real
sensors to read (sensors.py).
"""
import math
import time

G = 9.81                    # m/s2
COUNTS_PER_G = 8192         # as the real chip counts at the robot file's range of 4 g


class SimHardware:
    def __init__(self, servo_volts=7.9, pi_volts=8.0, tilt=None, range_cm=None, max_cm=300, sensors=None,
                 clock=time.monotonic):
        """tilt: (pitch, roll) in degrees, + = nose down, + = right side down. range_cm: how far away the
        thing in front of the head is; beyond max_cm it isn't heard. sensors: real ones, in their place."""
        self.power = False
        self.angles = {}            # channel -> servo angle, as last written
        self.volts = (servo_volts, pi_volts)
        self.tilt, self.range_cm, self.max_cm, self.sensors = tilt, range_cm, max_cm, sensors
        self._clock = clock
        self.buzzing = False
        self.writes = 0
        self.closed = False

    def set_servo_power(self, on):
        self.power = bool(on)

    def write_servos(self, angles):
        self.angles = dict(angles)
        self.writes += 1

    def release(self):
        self.angles = {}
        self.power = False

    def read_battery(self):
        return self.volts

    @property
    def sensor_rests(self):
        return self.sensors.rests if self.sensors else 0

    def read_feedback(self):
        if self.sensors:
            return self.sensors.read()
        felt = {}
        if self.tilt is not None:
            pull = _pull(*self.tilt)
            felt["imu"] = {"t": self._clock(), "accel": tuple(G * v for v in pull), "gyro": (0.0, 0.0, 0.0),
                           "temp_c": 21.0, "raw": (*(round(COUNTS_PER_G * v) for v in pull), 0, 0, 0, 0)}
        if self.range_cm is not None:
            heard = self.range_cm <= self.max_cm
            felt["range"] = {"t": self._clock(), "state": "ok" if heard else "no_echo",
                             "cm": self.range_cm if heard else None}
        return felt or None

    def buzzer(self, on):
        self.buzzing = bool(on)

    def close(self):
        self.release()
        if self.sensors:
            self.sensors.close()
        self.closed = True


def _pull(pitch, roll):
    """What a motion sensor feels along the body's x, y and z when the body leans this far (degrees), in g."""
    p, r = math.radians(pitch), math.radians(roll)
    return -math.sin(p), math.cos(p) * math.sin(r), math.cos(p) * math.cos(r)
