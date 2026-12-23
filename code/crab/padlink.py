"""Is the pad still there? Ask it, because a stick held still says nothing.

An Xbox pad speaks only when something on it changes. Held as still as a person can, a real one was
silent for 18 seconds (22 December 2026), so silence alone doesn't mean that it is out of range. Linux
notices a lost pad by itself, but only after 3 seconds or more (7.6 once), and the robot would walk on until then.

So while a stick is held and the pad is silent, PadReader has the pad asked something over Bluetooth
that it must always answer: its product number, which every Bluetooth LE game pad has. A real pad
answers in about 20 ms.

Only a pad paired to the robot can be asked. Python's D-Bus library talks to Bluetooth for us; without
it, or with a pad that never answers, nothing here ever says the pad is gone, and it is left to Linux.
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("crab.padlink")

BUS_BLUETOOTH = 0x05                                        # linux/input.h
PRODUCT_NUMBER = "00002a50-0000-1000-8000-00805f9b34fb"     # "PnP ID" in the Bluetooth standard
DEVICE, CHARACTERISTIC = "org.bluez.Device1", "org.bluez.GattCharacteristic1"
ASK_EVERY_S = 0.25
ANSWER_WAIT_S = 0.5     # a real pad's slowest answer of 865 took 0.05 s. Short enough that one miss doesn't stop the walk
SLOW = "if it is lost, the robot stops only after 3 s or more"


def find_question(objects, address):
    """Where BlueZ keeps the product number of the pad with this address. objects: its GetManagedObjects."""
    for pad, what in objects.items():
        if str(what.get(DEVICE, {}).get("Address", "")).lower() != address.lower():
            continue
        for path, what in objects.items():
            if (path.startswith(pad + "/")
                    and str(what.get(CHARACTERISTIC, {}).get("UUID", "")).lower() == PRODUCT_NUMBER):
                return path
    raise LookupError("Bluetooth lists no product number for this pad")


class BluezQuestion:
    """Calling it asks the pad once: it returns when the pad has answered, and raises if it doesn't."""

    def __init__(self, dbus, address):
        self.dbus, self.address = dbus, address
        self.bus = self.characteristic = None

    def __call__(self):
        if self.characteristic is None:
            if self.bus is None:
                self.bus = self.dbus.SystemBus(private=True)    # used by the asking thread alone
            root = self.bus.get_object("org.bluez", "/")
            objects = self.dbus.Interface(root, "org.freedesktop.DBus.ObjectManager").GetManagedObjects()
            found = self.bus.get_object("org.bluez", find_question(objects, self.address), introspect=False)
            self.characteristic = self.dbus.Interface(found, CHARACTERISTIC)
        self.characteristic.ReadValue(self.dbus.Dictionary({}, signature="sv"), timeout=ANSWER_WAIT_S)

    def close(self):
        if self.bus is not None:
            self.bus.close()


class PadLink(threading.Thread):
    """Asks in a thread of its own, so that waiting for an answer never holds up the sticks."""

    def __init__(self, question, clock=time.monotonic):
        super().__init__(name="padlink", daemon=True)
        self.question, self.clock = question, clock
        self.answered = None                # when the pad last answered. None: it never has
        self._wanted = threading.Event()
        self._quit = threading.Event()
        self._failing = False

    def want(self):
        """Ask the pad, now or as soon as the last question is dealt with. Returns at once."""
        self._wanted.set()

    def stop(self):
        self._quit.set()
        self._wanted.set()

    def run(self):
        while True:
            self._wanted.wait()
            if self._quit.is_set():
                break
            self._wanted.clear()
            self.ask()
            self._quit.wait(ASK_EVERY_S)
        self.question.close()

    def ask(self):
        try:
            self.question()
        except Exception as e:              # no answer, whatever the reason: PadReader draws the conclusion
            if not self._failing:
                if self.answered is None:
                    log.warning("the pad does not answer when asked whether it is still there: %s (%s)", SLOW, e)
                else:
                    log.info("the pad did not answer: %s", e)
            self._failing = True
        else:
            if self.answered is None:
                log.info("the pad answers when asked whether it is still there")
            self.answered = self.clock()
            self._failing = False


def _on_bluetooth(dev):
    return getattr(dev.info, "bustype", None) == BUS_BLUETOOTH and bool(dev.uniq)


def connect(dev, clock=time.monotonic):
    """A running PadLink for this input device, or None if it can't be asked anything."""
    if not _on_bluetooth(dev):
        return None                         # on a cable: Linux notices at once when it is pulled out
    try:
        import dbus
    except ImportError:
        log.warning("python3-dbus is not installed, so the pad can't be asked whether it is still there: %s", SLOW)
        return None
    link = PadLink(BluezQuestion(dbus, dev.uniq), clock)
    link.start()
    return link


def describe(dev, clock=time.monotonic):
    """For `check`: does this pad answer when asked? In words, or None for a pad on a cable."""
    if not _on_bluetooth(dev):
        return None
    try:
        import dbus
    except ImportError:
        return f"can't be asked whether it is still there: python3-dbus is not installed. {SLOW}"
    question = BluezQuestion(dbus, dev.uniq)
    try:
        question()                          # this one also looks up what to ask
        began = clock()
        question()
        return f"answers when asked, in {(clock() - began) * 1000:.0f} ms"
    except Exception as e:
        return f"does NOT answer when asked whether it is still there: {SLOW} ({e})"
    finally:
        question.close()
