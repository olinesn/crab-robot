"""A stand-in for the robot: it remembers what the servos were told and nothing else.

No physics. It lets the whole stack (walking, app, pad) run on a desk or a Mac, and lets the
tests read back exactly what a real robot's servos would have been sent.
"""


class SimHardware:
    def __init__(self, servo_volts=7.9, pi_volts=8.0):
        self.power = False
        self.angles = {}            # channel -> servo angle, as last written
        self.volts = (servo_volts, pi_volts)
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

    def read_feedback(self):
        return None

    def buzzer(self, on):
        self.buzzing = bool(on)

    def close(self):
        self.release()
        self.closed = True
