"""Asking the pad whether it is still there. The Bluetooth side is what a real Pi listed for a real pad."""
import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import crab.__main__ as cli
from crab import padlink

BLUEZ = json.loads((Path(__file__).parent / "data" / "xbox_pad_on_a_pi.json").read_text())["bluez"]
ADDRESS = "00:00:5e:00:53:01"          # evdev gives it in small letters, BlueZ in capitals
PAD = "/org/bluez/hci0/dev_00_00_5E_00_53_01"


class FakeDbus:
    """Stands where Python's dbus module would, with the real pad's objects on the bus."""

    def __init__(self, objects=BLUEZ):
        self.objects, self.reads, self.buses, self.gone = objects, [], [], False

    def SystemBus(self, private):
        assert private, "shared with nothing else: the asking thread uses it alone"
        self.buses.append(SimpleNamespace(
            get_object=lambda service, path, introspect=True: (service, str(path)), closed=False))
        self.buses[-1].close = lambda bus=self.buses[-1]: setattr(bus, "closed", True)
        return self.buses[-1]

    def Dictionary(self, content, signature):
        assert (content, signature) == ({}, "sv"), "BlueZ takes nothing else, and dbus can't guess it"
        return content

    def Interface(self, proxy, name):
        service, path = proxy
        assert service == "org.bluez"
        if name == "org.freedesktop.DBus.ObjectManager":
            assert path == "/"
            return SimpleNamespace(GetManagedObjects=lambda: self.objects)
        assert name in self.objects[path]

        def read(options, timeout):
            self.reads.append(path)
            if self.gone:
                raise RuntimeError("org.freedesktop.DBus.Error.NoReply")
            return b"\x02\x5e\x04\x13\x0b\x09\x05"           # what the real pad answers
        return SimpleNamespace(ReadValue=read)


def test_it_finds_the_real_pads_product_number():
    path = padlink.find_question(BLUEZ, ADDRESS)
    assert path == PAD + "/service0009/char000c"
    assert "read" in BLUEZ[path][padlink.CHARACTERISTIC]["Flags"]


def test_it_never_asks_another_device():
    other = {path.replace(PAD, PAD[:-2] + "02"): what for path, what in BLUEZ.items()}
    other[PAD[:-2] + "02"] = {padlink.DEVICE: {"Address": "00:00:5E:00:53:02"}}
    both = {**other, **BLUEZ}
    assert padlink.find_question(both, ADDRESS).startswith(PAD + "/")
    with pytest.raises(LookupError):
        padlink.find_question(other, ADDRESS)
    with pytest.raises(LookupError):
        padlink.find_question({PAD: BLUEZ[PAD]}, ADDRESS)       # an old pad: paired, but nothing to read


def test_an_answer_is_noted_with_its_time_and_no_answer_is_not():
    dbus, now = FakeDbus(), [100.0]
    link = padlink.PadLink(padlink.BluezQuestion(dbus, ADDRESS), clock=lambda: now[0])
    assert link.answered is None
    link.ask()
    assert link.answered == 100.0
    now[0], dbus.gone = 105.0, True
    link.ask()
    assert link.answered == 100.0, "the last sign of life was then"
    now[0], dbus.gone = 106.0, False
    link.ask()
    assert link.answered == 106.0
    assert len(dbus.reads) == 3 and len(dbus.buses) == 1


def test_it_asks_only_when_wanted_and_closes_its_line_when_stopped():
    dbus = FakeDbus()
    link = padlink.PadLink(padlink.BluezQuestion(dbus, ADDRESS))
    waits = []

    class Wanted:                       # the test's own clockwork: wanted three times, then stopped
        def wait(self):
            waits.append("wanted")
            if len(waits) == 4:
                link.stop()

        def set(self):
            pass

        clear = set

    link._wanted = Wanted()
    link._quit.wait = lambda seconds: waits.__setitem__(-1, seconds)
    link.run()
    assert len(dbus.reads) == 3
    assert waits[:3] == [padlink.ASK_EVERY_S] * 3, "a pause after each question"
    assert dbus.buses[0].closed


def test_a_pad_on_a_cable_is_not_asked(monkeypatch):
    monkeypatch.setitem(sys.modules, "dbus", FakeDbus())
    assert padlink.connect(SimpleNamespace(info=SimpleNamespace(bustype=0x03), uniq=ADDRESS)) is None
    assert padlink.connect(SimpleNamespace(info=SimpleNamespace(bustype=0x05), uniq="")) is None


def test_without_the_dbus_package_the_pad_still_drives(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "dbus", None)              # importing it fails
    assert padlink.connect(SimpleNamespace(info=SimpleNamespace(bustype=0x05), uniq=ADDRESS)) is None
    assert "python3-dbus" in caplog.text


def test_a_bluetooth_pad_gets_a_running_link(monkeypatch):
    monkeypatch.setitem(sys.modules, "dbus", FakeDbus())
    link = padlink.connect(SimpleNamespace(info=SimpleNamespace(bustype=0x05), uniq=ADDRESS))
    try:
        assert link.is_alive() and link.daemon, "it must not keep the program from ending"
    finally:
        link.stop()
        link.join(5)
    assert not link.is_alive()


# ---------------------------------------------------------------- saying so, when a pad can't be asked

def bluetooth_pad(**more):
    return SimpleNamespace(info=SimpleNamespace(bustype=0x05), uniq=ADDRESS, name="Xbox Wireless Controller", **more)


def test_a_pad_that_never_answers_is_a_warning_and_a_pad_that_does_is_noted_once(caplog):
    caplog.set_level(logging.INFO, "crab.padlink")
    dbus = FakeDbus({})                                         # Bluetooth lists nothing to ask it for
    link = padlink.PadLink(padlink.BluezQuestion(dbus, ADDRESS))
    link.ask()
    link.ask()
    (said,) = caplog.records
    assert said.levelno == logging.WARNING and "3 s" in said.getMessage()

    caplog.clear()
    dbus.objects = BLUEZ
    link.ask()
    link.ask()
    (said,) = caplog.records
    assert said.levelno == logging.INFO and "answers" in said.getMessage()

    caplog.clear()
    dbus.gone = True                                            # lost while driving: PadReader warns about that
    link.ask()
    link.ask()
    (said,) = caplog.records
    assert said.levelno == logging.INFO


def test_check_says_whether_the_pad_answers(monkeypatch):
    dbus, ticks = FakeDbus(), iter([10.0, 10.02])
    monkeypatch.setitem(sys.modules, "dbus", dbus)
    assert padlink.describe(bluetooth_pad(), clock=lambda: next(ticks)) == "answers when asked, in 20 ms"
    assert dbus.buses[0].closed

    dbus.gone = True
    said = padlink.describe(bluetooth_pad())
    assert said.startswith("does NOT answer when asked") and "NoReply" in said and "3 s" in said
    assert dbus.buses[1].closed

    monkeypatch.setitem(sys.modules, "dbus", None)
    assert "python3-dbus is not installed" in padlink.describe(bluetooth_pad())
    on_a_cable = SimpleNamespace(info=SimpleNamespace(bustype=0x03), uniq=ADDRESS)
    assert padlink.describe(on_a_cable) is None, "pulling out the cable is noticed at once"


def test_check_prints_it_under_the_pads_name(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "dbus", FakeDbus())
    closed = []
    pad = bluetooth_pad(close=lambda: closed.append(True))
    monkeypatch.setattr("crab.gamepad.find_pads", lambda evdev: [pad])
    cli._check_pads(SimpleNamespace(list_devices=lambda: ["/dev/input/event7"]))
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "  game pad: Xbox Wireless Controller"
    assert lines[1].strip().startswith("answers when asked")
    assert closed == [True]


def test_one_missed_answer_does_not_stop_the_walk(model):
    """The pad last answered at 0. It is asked again, says nothing, and the next question still comes in time."""
    from crab import gamepad
    next_question = gamepad.ASK_AFTER_S + padlink.ANSWER_WAIT_S + padlink.ASK_EVERY_S
    longest_answer = 0.05                                       # of 865, from the real pad
    assert next_question + 2 * gamepad.SEND_EVERY_S + longest_answer < model.safety["pad_quiet_s"]
