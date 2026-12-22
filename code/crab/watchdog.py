"""Tells systemd that the control loop is alive.

The service file sets WatchdogSec. If the loop ever hangs (a stuck I2C bus, say) the messages
stop, systemd kills the program, and the service's ExecStopPost runs `python3 -m crab release`
so the servos are not left holding the last pose. Run by hand, none of this does anything.
"""
from __future__ import annotations

import os
import socket


def notifier(environ=None):
    """-> a function that sends systemd a message such as "WATCHDOG=1", or None when this
    program was not started by systemd."""
    path = (os.environ if environ is None else environ).get("NOTIFY_SOCKET")
    if not path:
        return None
    if path.startswith("@"):
        path = "\0" + path[1:]          # Linux's "abstract" sockets are written with an @
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)

    def send(message):
        try:
            sock.sendto(message.encode(), path)
        except OSError:
            pass                        # systemd gone or restarting: nothing useful to do

    return send
