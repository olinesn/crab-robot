"""What the controller needs from a robot body, and the two things that provide it.

A body is any object with these methods (see sim.py for the smallest one):

  set_servo_power(on)       switch the servo supply
  write_servos(angles)      {channel: servo angle 0-180}; channels left out get no signal
  release()                 no signal to any servo, and the supply off: the robot goes limp
  read_battery()            (servo volts, Pi volts), or None if they can't be read
  read_feedback()           what the servos report about themselves, or None. Today's hobby
                            servos report nothing, so this is always None. Servos that report
                            position, speed and current (see ../../../roadmap.md) return it
                            here, which is what grip force, leg resistance and a learned
                            walking policy will all read.
  buzzer(on)
  close()
"""
from .sim import SimHardware

__all__ = ["SimHardware"]
