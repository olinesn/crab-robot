# Tilt and distance on the screen: the kit's two sensors

A design, asked for by the owner on 23 December 2026 as the first step of feature 4 in [roadmap.md](roadmap.md) ("Feeling what the robot feels"). **Part 1 is built: pretend readings travel the whole way to the screen. No real sensor is read yet.** The drivers of the motion sensor (part 2) and the ultrasonic sensor (part 3) are written and tested against stand-ins. The owner made its four choices the same day; each is marked where it applies. The build's parts are at the end, each written as the brief for a fresh session.

Other files: [design.md](design.md) (how the robot is driven) · [software.md](software.md) (the code and the messages) · [bench-test.md](bench-test.md) (the bench steps)

## The design in a few lines

- **What you see:** the app shows how far the robot leans (two angles: nose up or down, left or right) and how far away the nearest thing in front of the head is.
- **Where from:** the motion sensor on the robot's board and the kit's ultrasonic sensor on the head (an HC-SR04). The kit has both; nothing is bought. The motion sensor's socket is labelled MPU6050, but this robot's chip says it is an MPU-6500, a close relative. The program asks the chip which it is, and handles both.
- **Display only.** Nothing stops, slows or refuses because of these readings. ["Display only"](#display-only) says what would have to be true first.
- **The walk comes first.** A sensor that is missing or wrong shows "no reading", and the robot walks exactly as before. A sensor read that hangs can hold one update up; ["What a blocked read delays"](#what-a-blocked-read-delays) says by how much, and what bounds it.
- **How they are read:** both inside the 50 Hz loop, after the servos have their angles, with calls that never wait for the sensor. The motion sensor is one short I2C read per update (about half a millisecond). The ultrasonic sensor is pinged every fifth update, and its echo is collected on a later update from the times the kernel noted for it. No thread is added.
- **Where they travel:** sensor → `read_feedback()` → the controller → a new `sense` entry in the state message → the page. An older page ignores the entry. A newer page shows nothing when an older program doesn't send it.
- **Off until switched on.** The robot file ships with both sensors off. A robot's own `local.toml` switches them on.
- **This week, with no legs:** the build's branch is copied to a second folder on the Pi and run by hand with a pretend body and the real sensors. `~/crab-robot` stays as it is.
- **Not on a robot that stands until the bus is bounded.** The motion sensor is switched on in the robot's own folder only once the fix for a hung I2C bus (its own session, see ["Found on the way"](#found-on-the-way)) is in.
- **For later:** the axes, signs and units are chosen once, here and in the robot file, in the form a learned walking policy reads them. The raw values stay reachable. No filter and no policy is built now.
- **Open source throughout,** as the owner asked on 23 December 2026: Python's own modules for the motion sensor, and the kernel's GPIO library for the echo. Nothing comes from Freenove's folder.

## What the owner sees

**The owner chose this on 23 December 2026:** two short lines in the lower left corner of the video, always the same size. After seeing them the same day, the owner asked for "some HUD graphics to help display this information": the two pictures below the table. Bigger text was tried on a phone together with them, and the owner put it back to its first size.

| Line | Reads | Means |
|---|---|---|
| tilt | `tilt ↑2° ←1°` | the nose is 2° up, and the robot leans 1° to its left (left side down) |
| | `tilt level` | both angles under 1° |
| | `tilt –` | the motion sensor is switched on but gives no usable reading |
| distance | `ahead 43 cm` | the nearest thing the head's sensor heard in the last second is 43 cm away |
| | `ahead 1.2 m` | from 1 m on, in metres |
| | `ahead no echo` | the sensor works, and no ping in the last second came back |
| | `ahead –` | the ultrasonic sensor is switched on but gives no reading |

- **The tilt is also an artificial horizon:** a round dial beside the lines (to the right of the walk stick on a phone held sideways). It shows the body's lean, as the line does. It is not drawn across the video, because the camera is on a head that moves: over its picture the line would lie in the wrong place. With no usable reading it is an empty ring.
- **The distance is also a sight in the middle of the video,** where the ultrasonic sensor points: two brackets that close in as the thing gets nearer, with fixed marks at 1 m and 3 m. No echo shows no brackets, because wide-open ones would look like a clear way.
- **"No echo" is not "clear".** The first try on the bench, on 23 December 2026, showed why: with something about 118 cm in front, most pings gave no echo and only a few gave 118 cm. An ultrasonic sensor misses things that are soft, thin or slanted. So the screen says what the sensor did, not what is there.
- **The nearest of the last second,** so that a thing the sensor hears only now and then stays on the screen instead of flickering.
- **Arrows show which way the robot leans:** ↑ nose up, ↓ nose down, ← left side down, → right side down. Whole degrees: the sensor's noise is a few tenths of a degree, and a number that flickers is hard to read in one hand.
- **Nothing else on the screen moves when a reading changes.** STOP, the turn buttons and the sticks sit below the top bar, and the bar grows by a row when its chips no longer fit. Chips whose text changes width could therefore move STOP while driving. The lines and the pictures have fixed boxes instead, and a test checks that STOP stays where it is for every reading.
- **A line is hidden** when its sensor is switched off or the program is older than this feature.
- **The sensor sits on the head, beside the camera.** So "ahead" is ahead of the head. While the head is turned or tilted more than 15° from straight, the line reads `head sees 43 cm` instead.
- **No warning colours.** The robot's mark in the dial and the brackets each have one colour that never changes. A colour that warns would say "do something", and nothing acts on these readings yet.
- Also offered, and not chosen: two chips of fixed width in the top bar; or the tilt as a bubble on the robot drawing, like a round spirit level.

## Display only

No stop rule, speed limit or refusal reads these values. The controller stores them and puts them in the state message, and nothing else in the program looks at them. A test checks it (see [Tests](#tests)).

Before anything acts on a reading, all of these would have to be true:

1. **The level offset is measured on the finished body,** standing on a floor known to be level. A loose board can't give it. An uncorrected chip can be 3° off by itself.
2. **The readings are recorded while the robot walks** (bench step 11), so that it is known how much servo shake and footfalls move them. Tilt worked out from the pull of gravity alone is wrong whenever the body speeds up or slows down.
3. **A table of every input state against every robot mode** is shown first, and reviewed, as for any stop or battery rule (the table below is its display-only form). The battery rule's history shows why: its first version covered only "no answer".
4. **For the distance:** the head's real angle is known (hobby servos don't report it), and it is measured how often the sensor misses things. The first bench try already shows that it misses often.
5. **A count over hours,** on the real robot, of wrong readings per hour.
6. **The owner asks for it.**

## The walk comes first

What each sensor can do, and what follows. It is the same in every mode (resting, getting up, standing or walking, sitting down): no mode treats a reading differently, and no reading changes a mode.

| The sensor… | The loop | The screen |
|---|---|---|
| gives a good reading | stores it | the numbers |
| is missing or doesn't answer (the read fails at once, with an error) | rests the sensor at once: no reads for 1 s, then one try, then 2 s, 4 s… up to 30 s. One failed read is enough, so that a bus in trouble is left alone | `tilt –` once the last good reading is 0.5 s old |
| holds the bus, or the bus hangs (the read ends in the kernel's time-out) | rests the sensor for 30 s at once. After the third time-out it is left off until the program restarts. See the next section for what this delays | `tilt –` |
| is fine, but servo messages are failing | no sensor is tried in an update whose servo message failed: a bus in trouble gets no extra traffic, and the rule that cuts servo power is not held up | the last reading, for up to 0.5 s |
| has lost its settings (its supply dipped: an MPU-6500 comes back awake, at other ranges, and keeps sending numbers that look right) | once a second the loop reads one setting back. If it is not what was set: no reading, and the chip is set up afresh | `tilt –` for about a second |
| reads the same bytes 25 times running (stuck) | counts as no reading, rests the sensor, and sets it up afresh on the next try | `tilt –` |
| gives one wild value | stores it. Nothing acts on it. The screen's angle is an average over half a second | a short wobble |
| reports a pull more than 25 % away from 1 g on average (shaken, dropped, or at the wrong range) | stores it | `tilt –`: an angle worked out from it would be wrong |
| comes back after a gap | the next good reading counts at once | the numbers |
| ultrasonic: the echo line never rises (not plugged in, a wire off) | notes "none" 50 ms after the ping and pings again at the next turn | `ahead –` |
| ultrasonic: no echo (the echo line rises and runs to its full length) | notes "no echo". It doesn't ping again until the echo line is low | `ahead no echo`, once no ping of the last second was heard |
| ultrasonic: the echo line stays high for over a second (some copies of this sensor hang) | notes "none", and tries a ping once a second | `ahead –` |
| ultrasonic: its pins are held by another program, or the Pi's GPIO library is too old | the sensor is not started (its driver raises `CannotStart`); the loop tries again every 30 s, for as long as it takes | `ahead –` |
| any error inside the sensor code itself (a bug), or a reading that isn't one (a value missing, or not a number) | caught where the loop calls it, logged once, counted as no reading, and the sensor rests. It never reaches the rule "any error inside the control loop: servo power off" | `tilt –` / `ahead –` |

**After any failure the driver is closed, and a new one is made at the next try.** So the chip is set up afresh each time. Closing sends nothing on the bus, which may be what is in trouble.

**The 25 % is a starting value,** `PULL_OFF_BY` in `controller.py`. The bench may change it once the robot walks.

**A sensor is never rested for being slow by the clock alone.** Python lets one thread run at a time and passes the turn every 5 ms. A call that hands the turn over, as every I2C and GPIO call does, can wait several milliseconds to get it back while the web server or the video is busy. That is true of today's servo messages too. So a healthy sensor can look slow by a few milliseconds, and only an error or a time-out rests it.

### What this adds to the loop's time

This is a change to the loop's timing, so it went to the steward for the coordinator, and the coordinator's two points are answered here.

| | Added per update | Worst case |
|---|---|---|
| Sensors switched off (the robot file's default) | one `if` | the same |
| Motion sensor on, healthy | one I2C read of 14 bytes at 400 kHz: 0.43 ms, measured on the Pi (the middle of 1,000 reads; the longest 0.45 ms). Once a second, one more short read of a setting. Today an update's I2C traffic is about 3 ms | about 5.5 ms when another thread has Python's turn: measured on the Pi beside one thread that never rests, where every read took that long. The same holds for any I2C call in the loop, today's servo messages included |
| Motion sensor missing | one failed read, well under a millisecond, once per rest | the same |
| Ultrasonic sensor on | on every fifth update, two calls that raise and lower the trigger pin; from the second update after that, one call that asks the kernel for new edges and returns at once, until the echo has ended. Measured on the Pi: 3 µs in the middle, 42 µs at the longest | not measured beside a busy thread. If these calls hand Python's turn over as I2C calls do, each can cost 5 ms then; part 3 measures it |
| A read that hangs | — | one kernel time-out: see below |

- **The sensors are read after the servos have their angles,** at the end of the update. A few milliseconds lost there come out of the update's spare time, and never delay a servo message or a button of the same update. When a policy reads these values, the read moves to the start of the update, which is then a change of its own.
- **Why the motion sensor is read inside the loop and not by a thread:** the kernel runs one message at a time on the bus, whoever asks. A thread's read would still make a servo message wait, at a moment nobody chose, and a hung read would hold the servo messages up all the same. Read in the loop, it costs the same half millisecond at the same point of every update. A second I2C bus would be the only real separation, and the sensor's socket is wired to this one.
- **Why the ultrasonic sensor needs no thread either:** the echo can last 23 ms for 4 m, and far longer with no echo. But nothing has to wait for it. The kernel notes the time of each edge on the echo pin and keeps it until asked. The loop asks with a wait of zero, on the updates after a ping. Tried on the Pi on 23 December 2026: 60 pings out of 60 came back this way, all between 173.0 and 173.5 cm.
- **How the added time is measured on the Pi.** With `time_loop = true` under `[control]`, the loop times itself: for each update, how long its work took and how late it started. Once a minute, and when it exits, it logs one line: updates, mean and longest work time, the number that started more than 5 ms late, the mean and longest time spent in the sensors, the number of rests, and the count of failed servo messages. Two one-minute runs, sensors off and then on, **with a phone connected and the real camera's video playing**, give the difference. Without the phone, or with `--sim`'s drawn test card in the camera's place, the other threads have little to do and the run would flatter the result.

### What a blocked read delays

Reading the motion sensor does add one way to lose the bus that the robot doesn't have today: a chip that is cut off in the middle of a read can keep the data line held low, and then nothing on the bus gets through, the servo boards included. Nothing reads this chip today. Servo noise on the bus makes that more likely, and only the built robot can show how likely.

While a read is blocked, the loop does nothing else: no button is carried out and no rule is applied. On this Pi a blocked I2C message waits **1 s**, the kernel's default (read in its source; not measured). The program sets no time-out of its own today. So one blocked sensor read adds this to every rule in [design.md](design.md):

| Rule | Promised | Today, one blocked read adds | With the bus fix, one blocked read adds |
|---|---|---|---|
| STOP (B, the screen, Esc) | the next update, 20 ms | up to 1 s | about 50 ms; up to 0.3 s at worst |
| The driver's messages stop | 0.5 s | up to 1 s | about 50 ms; up to 0.3 s at worst |
| A pad paired to the Pi is gone | 1.5 s | up to 1 s | about 50 ms; up to 0.3 s at worst |
| A servo board stops answering | 0.5 s | nothing: no sensor is read in an update whose servo message failed | nothing |
| Cells low, flat or unread | a few seconds | up to 1 s | about 50 ms; up to 0.3 s at worst |
| Nobody touches anything | 2 min | up to 1 s | about 50 ms; up to 0.3 s at worst |

- **Today a blocked read breaks STOP's promise by itself.** Switch S2 always works.
- **What bounds it:** a shorter time-out for the whole bus. That changes how the servo boards' messages fail, so it is a change to a stop rule with its own table, and it has its own session since 23 December 2026 (see ["Found on the way"](#found-on-the-way)). The owner agreed to its rule the same day: a time-out of 20 ms for the whole bus, whichever program opened it. One I2C call can then hold the loop for about 50 ms (the time-out plus the bus controller's reset), or about 0.3 s in the worst case its code allows, when the controller tries to free a stuck data line.
- **The fix's own times are in its own table, not here** ([design.md](design.md), "When the I2C bus is in trouble"). It merged on 23 December 2026. By its plan of that day, in a hung bus STOP, a lost pad and the cell rules act within 0.1 s (0.6 s in that worst case), and servo power is off within 0.5 s (1.3 s in that worst case). Those times come from the program's code against a stand-in bus on a simulated clock; nothing of it was measured on the Pi. What a sensor read adds comes on top of them, once per hang. With a stand-in for the motion sensor on that bus, servo power still goes off within 0.5 s, and in the worst case after 1.5 s instead of 1.3 s.
- **Until that fix is in, the motion sensor is not switched on in a robot that stands.** This week's checks run on a pretend body with servo switch S2 off, where a blocked read delays nothing that matters.
- **How often it can happen:** once per hang, then 30 s of rest; three times at most in one run of the program. In a hang that also stops the servo messages of a robot that is up, the sensor is not read at all.
- **The ultrasonic sensor is not on the I2C bus** and has no call that can block this way.

## How each sensor is read

### The motion sensor (I2C address 0x68)

- **Which chip:** the program reads the chip's identity first. This robot's answers 0x70, an MPU-6500 (read on the Pi on 23 December 2026). 0x68 is the MPU-6050 that Freenove names and other kits may have.
- **Both chips are handled, as the owner chose on 23 December 2026,** so that the code is of use to other owners of the kit. The two differ in three ways that matter here: the MPU-6500 has a separate filter setting for its accelerometer, a different temperature formula, and it powers up awake where the MPU-6050 powers up asleep. The driver has one small entry per chip for these. The 14-byte read, the ranges and the scales are the same.
- **The MPU-6050's entry can only be checked against a stand-in chip here,** since this robot has no such chip. That is an exception to the repository's rule against adding what only a simulator can check, made by the owner for this one case. `check` says so when it meets one: "MPU-6050: not yet tried on a real chip". Any other answer (0x71 is an MPU-9250) is named by `check` and not used.
- **Set up without waiting:** a handful of short writes in one update (clock, turn-rate range ±500 °/s, acceleration range ±4 g, both filters at about 20 Hz so that 50 readings a second don't alias), then the settings are read back. Readings count from 0.1 s later, which the chip needs to settle. Nothing sleeps.
- **One read per update:** the register number and the 14 bytes travel as one I2C message pair that nothing can come between: acceleration x, y, z, temperature, turn rate x, y, z.
- **Once a second** it reads the acceleration range back. Both ranges are set to something other than the chip's power-on value, so a chip that has reset itself is caught. That an MPU-6500 behaves so after a reset is worked out from its register map; a bench check this week tries it.
- **Turned into the body's frame** with the mounting entry of the robot file (which chip axis is the body's x, y, z), and into the units below.
- **Nothing else.** No fusion of turn rate and gravity, no offset correction, no step counting. The chip's own filter is a setting, and the screen's half-second average is for the eye only.
- **Not through the kernel's own driver** for this chip family. It could time each sample in the kernel and give more than 50 a second, which only a later policy might want, and it needs a change to the Pi's boot files.

### The ultrasonic sensor (HC-SR04: trigger on GPIO27, echo on GPIO22)

- **Through the kernel's GPIO interface** (libgpiod, the package `python3-libgpiod`, version 2; the Pi has 2.2.1). It gives the time of each edge on the echo pin as the kernel saw it, so the distance doesn't depend on when Python gets to run.
- **It refuses the pins of servo power, the buzzer and the I2C bus,** whatever `local.toml` says. A trigger pin rests low, and low on GPIO4 switches the servos on.
- **It needs version 2 of that library,** which Debian Trixie has. Bookworm has 1.6, with another interface: there `check` says so and the line reads `–`. `setup_pi.sh` installs the package. The tests use a stand-in for it and never import it, so they run everywhere.
- **Every fifth update, a ping:** the trigger pin is raised, held for at least 10 µs by the clock, and lowered. Python's two calls alone left it high for as little as 6.7 µs when tried. Ten pings a second leaves the 60 ms between pings that the sensor asks for.
- **From the second update after a ping, a look:** have new edges arrived? A rising and a falling edge give the echo's length: 58 µs per centimetre. An echo from 3 m is over 17 ms after the ping, so nothing is missed by not looking sooner, and the loop makes fewer calls.
- **Three answers per ping:** a distance; "no echo" (the echo ran longer than 3 m's worth); or none (see the table above).
- **Why not gpiozero's own distance class,** which Freenove's test uses: it waits for ever if no echo ever comes, and it keeps showing the last distance when echoes stop. Both are the opposite of "no reading". It also runs a thread that wakes 2,000 times a second.
- **No smoothing.** The screen shows the nearest distance of the last second. A middle-of-three would throw away the single true echoes of a thing that is heard only now and then. This week's bench check counts readings that are too short, which the nearest-of-a-second would show.
- **The speed of sound is taken as 343 m/s** (20 °C). At 0 °C a true metre reads 3.5 cm long, at 35 °C 2.5 cm short.
- **Sound at 40 kHz** is above what people hear and inside what dogs and cats hear. It pings ten times a second whenever the sensor is switched on. If that bothers a pet, the fix is to ping only while a screen is connected, as the camera already does.
- **`check` becomes the way to try the sensor,** in place of Freenove's `ultrasonic.py`. It tries only a sensor that is switched on, because the reason for "off" may be that its wiring isn't known to be safe. Switched on, it pings for a second and shows the distance, "no echo", or that the echo line never rose.

## Axes, signs and units

Chosen once, for the screen and for a later policy. They go into the robot file, beside the frame it already defines (x forward, y left, z up, from the middle of the body). MicroDuck's walking policies use the same frame, and take exactly the first and third rows below from their motion sensor, 50 times a second.

| Value | Unit | Meaning |
|---|---|---|
| `gyro` | rad/s | turn rate about the body's x, y and z, right-hand rule: + about x rolls the right side down, + about y dips the nose, + about z turns left |
| `accel` | m/s² | what the sensor feels along the body's x, y and z. Standing still and level: (0, 0, +9.81) |
| which way is down | no unit | `-accel` scaled to length 1, while standing still: (0, 0, −1) when level. Policies call this the projected gravity |
| `tilt` (for the screen) | degrees | pitch, then roll, by the same right-hand rule: pitch + = nose down, roll + = right side down. Pitch = atan2(−ax, √(ay² + az²)), roll = atan2(ay, az), on the half-second average of `accel` |
| `range` (for the screen) | cm | from the face of the ultrasonic sensor, along the way the head points |
| `raw` | counts | the seven numbers as the chip gave them, in the chip's own axes |

**From the message to the screen,** so that the page's arrows can't be built backwards:

| `tilt` in the message | The screen | In words |
|---|---|---|
| `[2.1, -0.8]` | `tilt ↓2° ←1°` | nose 2° down, left side 1° down |
| `[-2.1, 0.8]` | `tilt ↑2° →1°` | nose 2° up, right side 1° down |
| `[0.4, -0.3]` | `tilt level` | both under 1° |

- **The robot's own level offset** (`level_deg` in `local.toml`) is taken off the screen's angles only. The raw and converted values are never changed by it.
- **The mounting entry is found this week** on the loose board, and checked again on the finished body. The chip's own drawing: seen from above with its dot at the top left, +x points right, +y away from you, +z up out of the chip. How the module sits in its socket, and the board in the body, is not written down anywhere that was found.
- **Freenove's code is no guide here:** its two files name the same two angles the opposite way round.

## The messages

`read_feedback()` returns `None` from a body with no sensors, as today. With sensors:

```
{"imu":   None, or {"t": seconds, "accel": (x, y, z), "gyro": (x, y, z), "temp_c": 31.2, "raw": (ax, ay, az, t, gx, gy, gz)},
 "range": None, or {"t": seconds, "state": "ok" or "no_echo", "cm": 43.2 or None, "raw": (ping, echo up, echo down)}}
```

- A key is left out when its sensor is switched off, and is `None` when it is on but has no reading.
- **A sensor slower than the loop gives its newest reading again until it has another.** The same `t` is the same reading, and counts once.
- **`raw` of a distance** is three times in nanoseconds: the ping, and the two edges of the echo line. A recording keeps them, so it can be put through the driver again, and shows how long the echo lasts when nothing answers.
- The controller keeps the latest in `controller.feedback`. That is where a policy will read it, 50 times a second. Servos that report back will add their own key later.

The state message gains one entry:

```
"sense": {"tilt": [2.1, -0.8], "range": ["ok", 43.2]}
```

| | Sent as |
|---|---|
| Both sensors switched off | `"sense": null` |
| A sensor switched off | its key is left out |
| Switched on, no reading | `"tilt": null`, `"range": null` |
| Tilt | `[pitch, roll]` in degrees, one decimal |
| Distance | `["ok", cm]` with one decimal: the nearest of the last second. Or `["no_echo", 300]`: no ping of the last second came back from within 300 cm |

- **An older page with a newer program:** it reads the entries it knows and ignores `sense`. Nothing else in the message changes.
- **A newer page with an older program:** no `sense` entry, so both lines stay hidden.
- **Other programs that read the state** (a logger, a later VR page) get the same entry. The `hello` message doesn't change.

## Settings

In the robot file, with the conventions above as comments:

```toml
[sensors.imu]              # the motion sensor on the board
enabled = false            # switched on per robot, in local.toml
address = 0x68
axes = ["+x", "+y", "+z"]  # which chip axis is the body's x, y and z. Found on the bench
gyro_range_dps = 500       # not the chip's power-on value (250), so that a reset shows
accel_range_g = 4          # likewise (2)
filter_hz = 20             # the chip's own low-pass filters
show_smooth_s = 0.5        # the screen's angles are an average over this long
level_deg = [0.0, 0.0]     # this robot's reading when it stands level: taken off the screen's angles

[sensors.range]            # the ultrasonic sensor on the head
enabled = false
trigger_pin = 27           # GPIO (stock)
echo_pin = 22              # GPIO (stock)
max_cm = 300               # beyond this a ping counts as "no echo" (stock uses 3 m too)
every_updates = 5          # one ping per this many updates: 10 a second
show_nearest_s = 1.0       # the screen shows the nearest distance heard in this long

[control]
time_loop = false          # true: the loop times itself and logs one line a minute
```

**Pins the ultrasonic driver refuses,** whatever `local.toml` says: GPIO2 and GPIO3 (the I2C bus), GPIO4 (servo power) and GPIO17 (the buzzer). It then claims no pin and says which one and why (`CannotStart`). Any other pin is allowed, an unused one too, which the "no reading" bench check needs.

## Checked on the real board this week, with no legs

The Pi sits on the robot's board; the legs are not on. A loose board can prove that a reading is right and how long it takes. It can't give the level offset of the finished body, nor show how the readings behave while servos shake the board.

**How it runs without touching the folder the servo steps use:**

- The build's branch is copied to a second folder: `bash code/deploy.sh <user>@<the Pi's name>.local crab-sensors`. `~/crab-robot` is left as it is.
- There it runs by hand with a pretend body, the real sensors and the real camera: `python3 -m crab --sim --real-sensors --real-camera --port 8081`. A pretend body sends no servo any signal and claims no pin, neither servo power (GPIO4) nor the buzzer (GPIO17). The real camera is there for the loop's timing: `--sim` alone shows a drawn test card, which loads the Pi far less than the camera's video does.
- **Servo switch S2 stays off for every check in this section.** With S2 on, a servo has power whenever no program holds the power pin: at once after a restart of the Pi, and again 5 to 23 s after a program has ended (measured on 23 December 2026). A servo is plugged in this week.
- The second folder gets a `local.toml` of its own: the PIN line copied from `~/crab-robot`, the two sensors switched on, and `time_loop = true`.
- **The robot program is stopped for these runs,** or its camera is free: only one program can have the camera, and a timing run whose video isn't playing is the flattering case again. So before a timing run counts, the video is seen playing on the phone. From bench step 9 on, the program starts at every boot, and stopping it then waits for the owner's "go".
- **Before the ultrasonic sensor is pinged again, two readings with a multimeter,** everything unpowered: the ohms from the board's ECHO pin to pin 15 of the Pi's header (GPIO22), call it R1, and from pin 15 to ground, R2. The board lowers the sensor's 5 V echo to a safe level only if both resistors are there and R2 is no more than about 1.9 times R1: the pin then gets 3.3 V or less. One resistor in the line and none to ground lowers nothing, because the pin draws next to no current. If the Pi on the header makes R2 hard to read, measure with the board lifted off. Any other result (R1 near 0, no R2, a chip in between, a reading that won't settle) counts as not shown: the sensor then stays unplugged until it has a divider, unless the owner decides to go on as the kit is wired. The sensor has answered about a hundred pings so wired, which doesn't show the pin is within its rating.
- Only one session uses the Pi at a time, and the bench sitting comes first.

**Two trials came first,** before any build session: a throwaway script, run once on the Pi by the bench sitting on 23 December 2026, with the robot program stopped and no servo plugged in.

| Trial | Result | What follows |
|---|---|---|
| Do the echo's edges and their times arrive through libgpiod, with no thread? | Yes: 60 pings out of 60, all 173.0 to 173.5 cm | the ultrasonic part stands as designed |
| How long is the trigger pin high between Python's two calls? | at least 6.7 µs, 8.4 µs in the middle; the sensor asks for 10 | the code waits out the rest of the 10 µs by the clock |
| How long do the GPIO calls take? | 3 µs in the middle, 42 µs at the longest | nothing |
| 1,000 motion reads, alone | 0.43 ms in the middle, 0.45 ms at the longest, none failed | the half millisecond holds |
| 1,000 motion reads beside one thread that never rests | 5.5 ms, every one | no sensor is rested for being slow; the loop is timed with a phone connected and the video playing |
| The chip as it powers up | identity 0x70, awake, ranges and filters at 0; 26.4 °C by the MPU-6500's formula (the MPU-6050's would give 41.8 °C); a pull of 1.02 g | it behaves as an MPU-6500's papers say |
| How long does this sensor's echo last with nothing in range? | not measured: every ping was answered | part 3's bench check times it |

**Then, per part, in two batches,** so that the sitting is asked for the Pi as few times as possible:

*Hands off (one script, about six minutes, one slot; the build session runs it when the sitting says the Pi is free):*

| Check | How | Pass |
|---|---|---|
| The chips answer | `python3 -m crab check` from the second folder. It names the motion sensor's chip and shows its tilt; it pings the ultrasonic sensor for a second and shows what came back | both shown |
| No reading | in the second folder's `local.toml`, set the motion sensor's `address` to 0x69 and the echo pin to an unused one, and start again | both lines read `–`, the log says the sensor rests, and the loop line is as with the sensors off |
| The loop, with and without | two one-minute runs, sensors off and then on, with a phone connected and the real camera's video playing. Compare the loop lines | mean work time up by less than 1 ms; no more late updates than without |
| A chip that resets | while the program runs: `i2cset -y 1 0x68 0x6B 0x80`, which tells the chip to reset itself | `tilt –` within a second, then the numbers again; the log says it was set up afresh |
| Both kinds of bus traffic | `python3 -m crab sense --seconds 120 --board-traffic`, with the robot program stopped and S2 off: 50 times a second it reads the motion sensor and sends both servo boards the "no signal" message that `release` sends. It claims no pin, so it first looks whether a board gives any servo a position, and doesn't start if one does | no failed message and no failed read in 6,000 updates |

*With the owner's hands (one visit, led by the bench sitting's session from a short script the build sessions hand it; about fifteen minutes):*

| Check | How | Pass |
|---|---|---|
| Which chip axis is which | lay the board flat, then lower its front edge, then its right edge. `check` prints the raw pull along each chip axis | the `axes` entry is filled in, and the screen then says ↓ when the front is lowered and → when the right side is lowered |
| Tilt against a known angle | tape the board and a phone to the same stiff sheet (a clipboard, a book). Read the phone's own level and the app, at level and at about 10°, 20° and 30° each way, nose and side. `python3 bench/mpu_bench.py tilt` records it, compares, and makes `mpu_on_a_pi.json` | within 2° of the phone after taking off the level reading |
| Distance against a tape measure | a flat book or box, square to the sensor, at 10, 20, 50, 100 and 200 cm | within 1 cm or 3 %, whichever is more. Out of 100 pings at each distance: how many gave no echo, and how many were off by more than 2 cm |
| A thing it hears poorly | the sensor as it stood on 23 December 2026, facing the thing about 118 cm away; then open space | the share of pings that hear it; the screen holds about 118 cm instead of flickering; open space reads `ahead no echo` |
| The recordings | the tilt: `python3 -m crab sense --record` during its checks, with the angles typed in as it goes. The distance: `python3 bench/ranger_bench.py`, see below | `mpu_on_a_pi.json` and `ranger_on_a_pi.json` are committed under `code/tests/data/`, each with a test that reads it |

**The distance recording is written by part 3's bench script,** [code/bench/ranger_bench.py](code/bench/ranger_bench.py), not by `sense --record`. The script's first lines say how to use it and what the file looks like. It takes its readings from the real driver, keeps each one whole with its `raw` times, and sorts them by tape distance. So pings with no answer at all are counted too. The test that reads the file puts the recorded edge times back through the same driver.

**After the legs are on** (the bench sitting adds these to its checklist; they are not this design's to run):

- **The level offset is measured again,** with the robot standing on a level floor, and written to `local.toml`.
- **The loop with real servo messages:** sensors off, then on, robot on its box with the legs stepping in the air (step 10), with a phone connected and the video playing. The loop lines and the count of failed servo messages are compared.
- **A recording during the first walk** (step 11): how much the tilt wobbles, whether the ultrasonic sensor's readings change while the servos run, and whether the motion sensor ever loses its settings or a read ever fails under servo load.
- **The mounting entry is checked** on the finished body: nose down reads ↓.

## When it reaches `main` and the Pi

The owner's rule for the Pi (22 December 2026, in [bench-test.md](bench-test.md)) is that before step 4 it gets `main` with the branches of all open pull requests merged in. So an open sensor pull request would reach `~/crab-robot` too, unless it is left out by name.

**The owner chose this on 23 December 2026: sensor code may be in `~/crab-robot`, switched off, but only after this week's first-servo and head steps (1i and 1j) have passed.**

- Until then the sitting's copies to the Pi leave the sensor pull requests out (the merge script's `SKIP`), and nobody merges them. Steps 1i and 1j run on the code the Pi has now, plus bench fixes.
- After that, each part merges when it is ready, and travels to the Pi with the next copy.
- What a robot with the sensors off then runs that it doesn't run today: one `if` per update where the sensors would be read; a `sense: null` entry in the state message; the new settings read from the robot file; a new, unused method in the I2C code. The loop's own timing is off unless `time_loop` is set.
- The sensors are switched on in `~/crab-robot`'s `local.toml` only after the robot has walked (step 11) with them off, and after the bus fix is in. Then the loop lines are compared.

Also offered, and not chosen: keeping all sensor code out of `~/crab-robot` until the robot has walked.

## Tests

New behaviour comes with tests. Time is a number the tests move forward themselves; nothing sleeps for real.

| Test | What it checks |
|---|---|
| The walk comes first: faults that take no time | Hypothesis makes up a drive and a pattern of sensor trouble (failing, lost settings, stuck, wild, raising an error of any kind). The servo angles sent, update by update, must equal those of the same drive with the sensors off. No fault, no mode change, no event |
| The walk comes first: a read that blocks | the stand-in sensor moves the clock forward by the time-out. The update after it carries out a waiting STOP; the walk goes on with no fault and no mode change; the sensor is then rested for 30 s, and left off after the third time. (The angles differ here, because the walk works from the time that passed.) |
| No sensor after a failed servo message | a stand-in bus fails one servo message; no sensor call is made in that update |
| Display only | with tilt at 80° and the distance at 2 cm, the robot stands, walks at the same speed and sits as with good readings |
| The motion sensor's driver | against two stand-in chips that behave as their register maps say, register by register, as `test_hardware_pi.py` does for the servo boards: an MPU-6500 (awake at power-on, its own accelerometer filter) and an MPU-6050 (asleep at power-on, one filter for both); high byte first; each range's scale; each chip's temperature formula; any other identity is named and not used; a chip that resets itself mid-run is caught within a second and set up afresh |
| The rests | on a simulated clock: one failed read rests the sensor; the rests double up to 30 s; a dead sensor is tried at most once per rest; a good read ends it; a call that merely took 8 ms rests nothing |
| Axes and angles | known pulls give known angles in every quarter; the mounting entry turns chip axes into body axes; the level offset moves the screen's angles and nothing else |
| **Real recordings from the Pi's own sensors** (`mpu_on_a_pi.json`, `ranger_on_a_pi.json`, as `xbox_pad_on_a_pi.json` is for the pad) | the recorded bytes, fed through the real driver, give the angles the phone's level showed, within 2°; the recorded edge times give the tape's distances; no 25 readings in a row are the same on the real chip, so the "stuck" rule can't fire on a healthy one |
| The ultrasonic sensor | on a simulated clock with a stand-in for the pins: edge times become distances; no look before the second update after a ping; no rising edge is "none"; an echo past 3 m is "no echo"; no ping while the echo is still high; a line high for over a second is "none"; the trigger is held at least 10 µs; pins held by another program, or no library, leave "none" and the loop untouched |
| The state message | `sense` has the shapes in the table above, with the nearest of the last second; every other entry is unchanged with the sensors off |
| The page (`tests/js/`) | each row of the two tables above (the lines, and message to screen); a state with no `sense` entry hides both lines; STOP's place is the same for every reading; `test_app_js.py` runs the page against the robot's real messages, as now |
| The loop's own timing | on a simulated clock: the logged numbers match a made-up series of work times and late starts; with `time_loop` off nothing is timed |
| `check` and `sense` | against stand-ins: `check` still moves nothing; `sense --board-traffic` sends only the no-signal message and claims no pin |

## The build, in parts

Three parts. Part 1 comes first; parts 2 and 3 start from part 1's branch and can run side by side, each in its own session and on its own branch. The owner chose on 23 December 2026 to start part 1 as soon as this design is ready, and parts 2 and 3 once the two trials on the Pi have confirmed it, which they did the same day. Each brief below is complete with this file beside it.

For every part: read `CLAUDE.md` first. The fix for a hung I2C bus (branch `claude/bus-time-out-620a0a`) changes `code/crab/__main__.py`, `code/crab/hardware/pi.py`, `code/tests/helpers.py` and `test_hardware_pi.py` at the same time: look whether it has merged, keep your own changes to those files small, and bring `main` in once it lands. Tests through the rig lock on the owner's Mac. Commit and push at each passing milestone. Timing tests run on simulated time. Nothing on the Pi without asking the bench sitting's session first, and S2 off for every sensor check. Only open-source libraries, and nothing copied from Freenove's folder. Draft pull request, CI Auto-fix, `/architect:review quick` before it is marked ready; the owner merges.

### Part 1: the path and the page, with pretend readings

- **Goal:** a reading travels from a body to the screen, and the loop can time itself. No real sensor yet. The owner sees both lines on a phone, with pretend readings.
- **Files:**
  - `code/crab/hardware/__init__.py`: the `read_feedback()` contract above.
  - `code/crab/hardware/sensors.py`, new: the container, with a named slot for each sensor (both empty), the rule for misses, time-outs and rests, and one `check` hook and one `sense` hook per slot. It is the only thing that calls a sensor. Parts 2 and 3 then only add their own file and name it in their slot.
  - `code/crab/hardware/sim.py`: pretend readings, with `--sim-tilt` and `--sim-range` beside `--sim-volts`.
  - `code/crab/controller.py`: the read at the end of the update inside a catch-all, skipped after a failed servo message; `controller.feedback`; the half-second average and the nearest of a second; the `sense` entry; the loop's timing line behind `time_loop`.
  - `code/crab/model.py` and the robot file: the `[sensors]` and `time_loop` settings, and the conventions.
  - `code/crab/__main__.py`: `--real-sensors` and `--real-camera` with `--sim` (a pretend body with the board's real sensors, and with the Pi's real camera instead of the test card); the bench command `sense`, which prints what the container's sensors give, twice a second, and can record it (`--record`); `check` calls the hook of each sensor that is switched on.
  - `code/web/`, `code/tests/js/`, `test_app_js.py`: the two lines in the lower left corner of the video.
  - `software.md` and `design.md`: the message table, the new command, the screen.
- **Tests:** both "the walk comes first" rows and "display only", with a stand-in sensor; no sensor after a failed servo message; the rests; the state message; the loop's timing; the page.
- **Bench check:** none on the board. The owner reads both lines on a phone held in one hand, from the Mac or the Pi's `--sim`, with `--sim-tilt 3,-2 --sim-range 43`.
- **Done:** tests green, and the owner has said the lines read well. It tells the steward at once when the branch has the container and the state message, since parts 2 and 3 start from there.

### Part 2: the motion sensor

- **Starts from:** part 1's branch.
- **Goal:** the real tilt on the screen, the time it costs, and a recording.
- **Files:** `code/crab/hardware/mpu.py`, new (identity, set-up, one read, the once-a-second look, conversion; the facts are in ["Facts"](#facts-and-where-they-come-from)); a combined write-then-read for `LinuxI2C` in `hardware/pi.py`; its name in its slot; `sense --board-traffic`; tests, and the two stand-in chips; [code/bench/mpu_bench.py](code/bench/mpu_bench.py), which does all its rows on the board.
- **Tests:** the driver against both stand-in chips; axes and angles; the recording, which is from this robot's MPU-6500.
- **Bench check** (from `~/crab-sensors`, with `bench/mpu_bench.py`, whose first lines say how): the hands-off batch, then its rows of the owner's visit. It fills in `axes` in the robot file.
- **The recording** is made by `sense --record`, which that script starts. The script then cuts it down to `mpu_on_a_pi.json`: 20 s lying still, and the 2.5 s before each angle typed. The test puts the recorded bytes through the driver again.
- **Done:** tests green, the bench rows have their numbers in the pull request, and `mpu_on_a_pi.json` is committed with the test that reads it.

### Part 3: the ultrasonic sensor

- **Starts from:** part 1's branch.
- **Goal:** the real distance on the screen, from calls that never wait.
- **Files:** `code/crab/hardware/ranger.py`, new; its name in its slot; `python3-libgpiod` in `setup_pi.sh`; tests with a stand-in for the pins; and in `roadmap.md`, the open-code table's line for trying the ultrasonic sensor, which names gpiozero today and should name `python3 -m crab check` on libgpiod.
- **Tests:** the ultrasonic sensor's row above; `close()` frees the pins.
- **Bench check:** first the two multimeter readings (ECHO to pin 15, pin 15 to ground), before any ping. Then its rows of the hands-off batch (the chips answer, no reading, the loop lines with this sensor on), then its rows of the owner's visit.
- **Done:** tests green, the bench rows have their numbers, and `ranger_on_a_pi.json` is committed with the test that reads it.

### Together

When parts 2 and 3 are green, one of the two sessions makes a branch that merges both and pushes it. The tests run on it, and it is what goes to `~/crab-sensors`. (The owner's merge-all script tests such a combination and keeps no copy, so it can't be the source.) The owner then sees both real readings on the phone. That is this week's goal.

## Not decided, or not known

- **How the board sits in the body,** and so the mounting entry: found by tilting, this week and again on the finished body.
- **Whether the echo reaches the Pi's pin at 5 V or 3.3 V.** Freenove publishes no drawing of the board. Their kit is made to be wired this way, and the sensor has worked so wired since 23 December 2026. Two multimeter readings settle it, and come before the next ping (see the bench checks).
- **Whether this chip is a real MPU-6500 or a look-alike.** The identity can't say. The tilt check, and a temperature near the room's, are the evidence.
- **How long this ultrasonic sensor's echo lasts when nothing answers:** 38 ms is often quoted, others measured about 200 ms, and some copies never let go. The first trial never missed an echo, so it is still open.
- **Whether the GPIO calls hand Python's turn over** as I2C calls do, and so can cost 5 ms beside a busy thread.
- **How the readings behave while servos run:** electrical noise on the echo line and on the bus, shake on the motion sensor, dips in the chip's supply. Only the built robot can say.
- **Whether half a second and one second are the right windows for the screen** once the robot walks.
- **Whether the 14 bytes come from one sampling moment** on an MPU-6500. The MPU-6050's papers promise it; the MPU-6500's don't mention it.
- **The ranges and filters suit the screen.** A policy may want others; they are settings. MicroDuck's training allows for 0 to 20 ms of delay, and the MPU-6500's accelerometer filter at 20 Hz uses 19.8 ms of that; at 41 Hz it is 11.8 ms.
- **Turn-rate offset** (a still sensor reads a small turn rate, typically up to 5 °/s here) is left in the values. MicroDuck's training doesn't allow for one, so a policy will need it measured at rest and taken off. Nothing here does.

## Found on the way

Not part of this design. Reported to the steward for the coordinator on 23 December 2026, and **it has its own session since then** ("crab-robot: hung I2C bus cuts servo power late", branch `claude/bus-time-out-620a0a`), which the owner asked to finish before bench step 9.

- **A hung I2C bus may take 5 s to cut servo power, not 0.5 s.** The rule "a servo board stops answering: servo power off after 0.5 s" counts 25 failed messages. That is 0.5 s when each fails at once, as it does when a board doesn't answer. This Pi's bus driver has the kernel's default time-out of 1 s per message, which is how long a message would take to fail if the clock line were held low. The loop would then tell systemd it is alive only every 25 s, so systemd's 5 s watchdog would end the program and run `release` first. Read from the kernel's and this program's code; not tried.
- This design depends on that fix in one place: the longest time one I2C call can hold the loop, in ["What a blocked read delays"](#what-a-blocked-read-delays). The fix also asks both servo boards ten times a second whether they are still set up, which is four short messages more every 0.1 s on the bus the motion sensor shares.
- **Every I2C call in the loop can cost about 5 ms while another thread is busy.** Measured on the Pi on 23 December 2026 for the motion read, beside one thread that never rests. Today's loop sends two servo messages per update, so it has the same exposure. The program's other threads (the web server, the video, the pad) are busy only in bursts, and how much the real loop loses to them is not measured. The loop's own timing line, with a phone connected and the video playing, will show it.

## Facts, and where they come from

Researched on 23 December 2026. Read in the source unless marked. Nothing was copied from Freenove's code.

| Fact | Source |
|---|---|
| This robot's motion sensor answers 0x70 at register 0x75; the bus driver is `i2c_designware`, at 400 kHz; the Pi has gpiozero 2.0.1, lgpio 0.2.2 and python3-libgpiod 2.2.1 | read on the Pi by the bench sitting, 23 December 2026 |
| The ultrasonic sensor, wired as Freenove shows, answers their test program. A book held at about 20, 50 and 100 cm read 16.8, 47.9 and 90.1 cm (judged by eye). With something about 118 cm in front, most pings gave no echo | the bench sitting, 23 December 2026, 7:27 to 7:33 AM |
| 0x70 = MPU-6500, 0x68 = MPU-6050, 0x71 = MPU-9250 | MPU-6500 register map (RM-MPU-6500A-00, rev. 2.1) p. 44; MPU-6050 register map (RM-MPU-6000A, rev. 4.0) p. 46; the Linux kernel's `inv_mpu_iio.h` |
| Both chips: clock = 0x01 to register 0x6B; a reset = 0x80 to the same; turn-rate range in 0x1B (0x08 = ±500 °/s, 65.5 counts per °/s); acceleration range in 0x1C (0x08 = ±4 g, 8,192 counts per g); 14 bytes from 0x3B: acceleration x, y, z, temperature, turn rate x, y, z, each 16 bits, signed, high byte first | both register maps |
| MPU-6500: awake at power-on (0x6B = 0x01); the accelerometer's filter is register 0x1D, the gyro's 0x1A; setting 4 = 20 Hz (delay 9.9 ms gyro, 19.8 ms accelerometer), setting 3 = 41 Hz (5.9 and 11.8 ms); temperature = raw / 333.87 + 21 °C; usable 100 ms after power-up at most | its register map pp. 10, 14, 15, 33; its datasheet (PS-MPU-6500A-01, rev. 1.3) |
| MPU-6050: asleep at power-on (0x6B = 0x40); one filter register, 0x1A, for both; setting 4 = about 20 Hz (delay 8.3 ms gyro, 8.5 ms accelerometer); temperature = raw / 340 + 36.53 °C. After a reset it is asleep, and reads back its settings as 0 | MPU-6050 register map pp. 9, 13; datasheet (PS-MPU-6000A, rev. 3.4) |
| After a reset an MPU-6500 is awake at ±250 °/s and ±2 g with its filters off, so only reading a setting back shows it | worked out from the reset values in the register map; this week's bench check tries it |
| The chip's axes: seen from above with the dot at the top left, +x right, +y away, +z up; lying flat it reads +1 g on z | both datasheets (MPU-6500 p. 34, MPU-6050 p. 40) |
| A missing device fails at once with error 121; the default time-out is 1 s per message; the kernel runs one message at a time on a bus; `I2C_TIMEOUT` changes it for every device on the bus; a write and a read can go as one pair with `I2C_RDWR`, from Python's own `fcntl` and `ctypes` | the Raspberry Pi kernel's `i2c-core-base.c`, `i2c-designware-master.c`, `i2c-dev.c` (branch rpi-6.12.y) |
| A chip cut off mid-read can hold the data line low until it is clocked free | Texas Instruments' note SCPA069, on I2C in general; for this chip, reports only |
| One motion read is 17 bytes of 9 bits: 0.39 ms at 400 kHz | arithmetic |
| Python passes the turn between threads every 5 ms. On the Pi, one motion read took 0.43 ms alone and 5.5 ms beside one busy thread, 1,000 reads each | `sys.getswitchinterval()`; the trial script, run by the bench sitting on 23 December 2026 |
| Through libgpiod with no thread: 60 of 60 pings answered, 173.0 to 173.5 cm; the trigger pin high for 6.7 µs at least between Python's two calls; GPIO calls 3 µs in the middle | the same trial |
| With a 20 ms time-out for the whole bus, one I2C call holds the loop for about 50 ms in a hung bus, 0.3 s at worst | the hung-bus session, from the kernel's source (6.18); to be measured on the Pi |
| The ultrasonic sensor: HC-SR04, trigger GPIO27, echo GPIO22, on the head; Freenove's test uses gpiozero's distance class with a limit of 3 m | Freenove's `ultrasonic.py` and tutorial (their commit b7d228c) |
| HC-SR04: trigger at least 10 µs; echo 58 µs per cm; 2 to 400 cm; a 15° beam; over 60 ms between pings; 5 V. With no echo: 38 ms is often quoted, others measured about 200 ms, and some copies never let go | its datasheet (the copy at SparkFun); forum reports |
| gpiozero's distance class waits for ever with no echo, and keeps its last value when echoes stop; its edge watching wakes a thread 2,000 times a second | gpiozero 2.0.1's source and its issue 1071; lgpio's source |
| libgpiod keeps each edge with the kernel's time until asked, and asking with a wait of zero returns at once. Debian Trixie has version 2.2.1, Bookworm 1.6.3 with another Python interface | libgpiod's Python bindings; Debian's package lists |
| MicroDuck's policies take the turn rate in rad/s and the projected gravity as a unit vector, (0, 0, −1) upright, in a frame with x forward, y left, z up, at 50 Hz; training allows 0 to 20 ms of delay and no turn-rate offset | pollen-robotics/microduck (`duck-control/src/imu.rs`, `obs.rs`) and microduck_rl (`microduck_velocity_env_cfg.py`) |
| Licences: gpiozero BSD-3-Clause, lgpio Unlicense, libgpiod's Python bindings LGPL-2.1-or-later (used as the system's package, not copied in); Freenove's code CC BY-NC-SA 3.0, so none of it is used | each project's licence file |
