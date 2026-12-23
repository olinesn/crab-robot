"""What the controller needs from a robot body, and the two things that provide it.

A body is any object with these methods (see sim.py for the smallest one):

  set_servo_power(on)       switch the servo supply
  write_servos(angles)      {channel: servo angle 0-180}; channels left out get no signal
  release()                 no signal to any servo, and the supply off: the robot goes limp
  read_battery()            (servo volts, Pi volts), or None if they can't be read
  read_feedback()           what the robot feels: see below. None from a body with no sensors
  buzzer(on)
  close()

and these two numbers, which only ever go up. A body that leaves them out counts as 0:

  bad_writes                updates of the servos that failed. After one, no sensor is read in that update
  sensor_rests              times a sensor was put to rest (sensors.py)

read_feedback() is called at the end of every update, 50 times a second, and must return at once:

  {"imu":   None, or {"t": seconds, "accel": (x, y, z), "gyro": (x, y, z), "temp_c": 31.2,
                      "raw": (ax, ay, az, t, gx, gy, gz)},
   "range": None, or {"t": seconds, "state": "ok" or "no_echo", "cm": 43.2 or None,
                      "raw": (ping, echo up, echo down)}}

  - A key is left out when its sensor is switched off, and None when it is on but has no reading.
  - "t" is when the reading was taken. A sensor slower than the loop gives its newest reading again
    until it has another: the same "t" is the same reading.
  - Axes, signs and units are in the robot file, under [sensors.imu]. "raw" is as the chip gave it;
    the distance's are three times in ns, on the clock of "t". A pretend distance has none.

Today's hobby servos report nothing about themselves. Servos that report position, speed and current
(see ../../../roadmap.md) add a key of their own here, which is what grip force, leg resistance and a
learned walking policy will all read.
"""


class CannotStart(RuntimeError):
    """The sensor can't be used, and a second from now won't be different: its pins are held by another
    program, or a library is missing. It is tried again after the longest rest, for as long as it takes."""


from .sim import SimHardware      # noqa: E402  after the class: a driver and sensors.py both import that from here

__all__ = ["CannotStart", "SimHardware"]
