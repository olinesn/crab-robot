# Tilt and distance on the screen: the kit's two sensors

A design, asked for by the owner on 23 December 2026 as the first step of feature 4 in [roadmap.md](roadmap.md) ("Feeling what the robot feels"). **Nothing here is built yet.** The build's parts are at the end, each written as the brief for a fresh session.

Other files: [design.md](design.md) (how the robot is driven) · [software.md](software.md) (the code and the messages) · [bench-test.md](bench-test.md) (the bench steps)

## The design in a few lines

- **What you see:** the app shows how far the robot leans (two angles: nose up or down, left or right) and how far away the nearest thing in front of the head is.
- **Where from:** the motion sensor on the robot's board and the kit's ultrasonic sensor on the head (an HC-SR04). The kit has both; nothing is bought. The motion sensor's socket is labelled MPU6050, but this robot's chip says it is an MPU-6500, a close relative. The program asks the chip which it is.
- **Display only.** Nothing stops, slows or refuses because of these readings. ["Display only"](#display-only) says what would have to be true first.
- **The walk comes first.** A sensor that is missing, slow or wrong shows "no reading", and the robot walks exactly as before. A test holds the program to that: the servo angles sent must be the same with the sensors working, broken or off.
- **How they are read:** both inside the 50 Hz loop, with calls that never wait. The motion sensor is one short I2C read per update (about half a millisecond). The ultrasonic sensor is pinged every fifth update, and its echo is collected on a later update from the times the kernel noted for it. No thread is added.
- **Where they travel:** sensor → `read_feedback()` → the controller → a new `sense` entry in the state message → the page. An older page ignores the entry. A newer page shows nothing when an older program doesn't send it.
- **Off until switched on.** The robot file ships with both sensors off. A robot's own `local.toml` switches them on. So the code that first powers a servo, and later first walks, reads no sensor.
- **This week, with no legs:** the build's branch is copied to a second folder on the Pi and run by hand with a pretend body and the real sensors. `~/crab-robot` stays on `main`.
- **For later:** the axes, signs and units are chosen once, here and in the robot file, in the form a learned walking policy reads them. The raw values stay reachable. No filter and no policy is built now.
- **Open source throughout,** as the owner asked on 23 December 2026: Python's own modules for the motion sensor, and the kernel's GPIO library for the echo. Nothing comes from Freenove's folder.

## What the owner sees

**Owner's choice: pending** (to be asked on 23 December 2026). Recommended: two more chips in the top bar, the app's existing place for readings.

| Chip | Reads | Means |
|---|---|---|
| tilt | `tilt ↑2° ←1°` | the nose is 2° up, and the robot leans 1° to its left (left side down) |
| | `level` | both angles under 1° |
| | `tilt –` | the motion sensor is switched on but gives no usable reading |
| distance | `ahead 43 cm` | the nearest thing the head's sensor hears is 43 cm away |
| | `ahead 1.2 m` | from 1 m on, in metres |
| | `ahead clear` | the sensor works and nothing echoes within 3 m |
| | `ahead –` | the ultrasonic sensor is switched on but gives no reading |

- **Arrows show which way the robot leans:** ↑ nose up, ↓ nose down, ← left side down, → right side down. Whole degrees: the sensor's noise is a few tenths of a degree, and a number that flickers is hard to read in one hand.
- **A chip is hidden, not empty,** when its sensor is switched off or the program is older than this feature. This is how the other chips behave.
- **The sensor sits on the head, beside the camera.** So "ahead" is ahead of the head. While the head is turned or tilted more than 15° from straight, the chip reads `head sees 43 cm` instead.
- **Colours:** none. A warning colour would say "do something", and nothing acts on these readings yet.
- The alternative offered: the distance drawn at the bottom middle of the video, and the tilt as a bubble on the robot drawing, like a round spirit level. It reads faster at a glance, costs no room in the bar, and is more to build. It can follow later, from the same message.

## Display only

No stop rule, speed limit or refusal reads these values. The controller stores them and puts them in the state message, and nothing else in the program looks at them. A test checks it (see [Tests](#tests)).

Before anything acts on a reading, all of these would have to be true:

1. **The level offset is measured on the finished body,** standing on a floor known to be level. A loose board can't give it. An uncorrected chip can be 3° off by itself.
2. **The readings are recorded while the robot walks** (bench step 11), so that it is known how much servo shake and footfalls move them. Tilt worked out from the pull of gravity alone is wrong whenever the body speeds up or slows down.
3. **A table of every input state against every robot mode** is shown first, and reviewed, as for any stop or battery rule (the table below is its display-only form). The battery rule's history shows why: its first version covered only "no answer".
4. **For the distance:** the head's real angle is known (hobby servos don't report it), and it is measured how often the sensor misses soft, thin or slanted things. An ultrasonic sensor hears a wall well and a chair leg or a curtain poorly.
5. **A count over hours,** on the real robot, of wrong readings per hour.
6. **The owner asks for it.**

## The walk comes first

What each sensor can do, and what follows. It is the same in every mode (resting, getting up, standing or walking, sitting down): no mode treats a reading differently, and no reading changes a mode.

| The sensor… | The loop | The screen |
|---|---|---|
| gives a good reading | stores it | the numbers |
| is missing or doesn't answer (the read fails at once) | counts a miss. After 5 in a row it rests the sensor: no reads for 1 s, then one try, then 2 s, 4 s… up to 30 s | `tilt –` once the last good reading is 0.5 s old |
| answers slowly (a call over 5 ms; a healthy read takes about 0.5 ms) | rests the sensor at once, as above. One slow call per rest is the most the loop ever pays | `tilt –` / `ahead –` |
| has lost its settings (its supply dipped: an MPU-6500 comes back awake, at other ranges, and keeps sending numbers that look right) | once a second the loop reads one setting back. If it is not what was set: no reading, and the chip is set up afresh | `tilt –` for about a second |
| reads the same bytes 25 times running (stuck) | counts as no reading, rests the sensor, and sets it up afresh on the next try | `tilt –` |
| gives one wild value | stores it. Nothing acts on it. The screen's angle is an average over half a second | a short wobble |
| reports a pull far from 1 g on average (shaken, dropped, or at the wrong range) | stores it | `tilt –`: an angle worked out from it would be wrong |
| comes back after a gap | the next good reading counts at once | the numbers |
| ultrasonic: the echo line never rises (not plugged in, a wire off) | notes "none" 50 ms after the ping and pings again at the next turn | `ahead –` |
| ultrasonic: nothing in range (the echo runs to its full length) | notes "clear". It doesn't ping again until the echo line is low | `ahead clear` |
| ultrasonic: the echo line stays high for over a second (some copies of this sensor hang) | notes "none", and tries a ping once a second | `ahead –` |
| ultrasonic: its pins are held by another program | the sensor is not started; the loop tries again every 30 s | `ahead –` |
| any error inside the sensor code itself (a bug) | caught where the loop calls it, logged once, counted as no reading, and the sensor rests. It never reaches the rule "any error inside the control loop: servo power off" | `tilt –` / `ahead –` |

**What this adds to the loop's time.** This is a change to the loop's timing, so it goes to the steward for the coordinator with this table before the first file.

| | Added per update | Worst case |
|---|---|---|
| Sensors switched off (the robot file's default) | one `if` | the same |
| Motion sensor on, healthy | one I2C read of 14 bytes at 400 kHz: 0.39 ms on the wire, about 0.5 ms with Python and the kernel around it (to be measured). Once a second, one more short read of a setting. Today an update's I2C traffic is about 3 ms | — |
| Motion sensor missing | one failed read, well under a millisecond, five times; then one per rest | the same |
| The I2C bus itself hung | one read that waits for the kernel's time-out, once per rest (at most every 30 s after a minute) | 1 s: the kernel's default on this Pi, for every message on the bus. A hung bus stops the servo messages in the same way, with or without this feature (see ["Found on the way"](#found-on-the-way)) |
| Ultrasonic sensor on | one call that asks the kernel for new edges and returns at once; on every fifth update, two more that raise and lower the trigger pin. Tens of microseconds (to be measured) | the same: none of these calls can wait |

- **Why the motion sensor is read inside the loop and not by a thread:** the kernel runs one message at a time on the bus, whoever asks. A thread's read would still make a servo message wait, at a moment nobody chose, and a hung read would hold the servo messages up all the same. Read in the loop, it costs the same half millisecond at the same point of every update, and a later policy gets one reading per update, taken at a known time.
- **Why the ultrasonic sensor needs no thread either:** the echo can last 23 ms for 4 m, and far longer with nothing in range. But nothing has to wait for it. The kernel notes the time of each edge on the echo pin and keeps it until asked. The loop asks once per update, with a wait of zero.
- **What can't be ruled out:** the motion sensor's reads share the bus with the servo messages. Reading it adds traffic to the bus, not a new way to hang it, but only the bench can show how the bus behaves with both.
- **How the added time is measured on the Pi.** The loop times itself: for each update, how long its work took and how late it started. Once a minute, and when it exits, it logs one line: updates, mean and longest work time, the number that started more than 5 ms late, the mean and longest time spent in the sensors, the number of rests, and the count of failed servo messages. Two one-minute runs, sensors off and then on, give the difference. This costs two clock reads per update.

## How each sensor is read

### The motion sensor (I2C address 0x68)

- **Which chip:** the program reads the chip's identity first. This robot's answers 0x70, an MPU-6500 (read on the Pi on 23 December 2026). 0x68 is an MPU-6050 and 0x71 an MPU-9250, which reads like an MPU-6500. Any other answer is named by `check` and not used.
- **The two differ in three ways that matter here:** the MPU-6500 has a separate filter setting for its accelerometer, a different temperature formula, and it powers up awake where the MPU-6050 powers up asleep. The driver has one small entry per chip for these. The 14-byte read, the ranges and the scales are the same.
- **Set up without waiting:** a handful of short writes in one update (wake, turn-rate range ±500 °/s, acceleration range ±4 g, both filters at about 20 Hz so that 50 readings a second don't alias), then the settings are read back. Readings count from 0.1 s later, which the chip needs to settle. Nothing sleeps.
- **One read per update:** the register number and the 14 bytes travel as one I2C message pair that nothing can come between: acceleration x, y, z, temperature, turn rate x, y, z.
- **Once a second** it reads the acceleration range back. Both ranges are set to something other than the chip's power-on value, so a chip that has reset itself is caught.
- **Turned into the body's frame** with the mounting entry of the robot file (which chip axis is the body's x, y, z), and into the units below.
- **Nothing else.** No fusion of turn rate and gravity, no offset correction, no step counting. The chip's own filter is a setting, and the screen's half-second average is for the eye only.

### The ultrasonic sensor (HC-SR04: trigger on GPIO27, echo on GPIO22)

- **Through the kernel's GPIO interface** (libgpiod, the package `python3-libgpiod`). It gives the time of each edge on the echo pin as the kernel saw it, so the distance doesn't depend on when Python gets to run.
- **Every fifth update, a ping:** the trigger pin is raised and lowered again (the sensor needs at least 10 µs high). Ten pings a second leaves the 60 ms between pings that the sensor asks for.
- **Every update, a look:** have new edges arrived? A rising and a falling edge give the echo's length: 58 µs per centimetre.
- **Three answers:** a distance; "clear" (the echo ran longer than 3 m's worth: nothing within range); or none (see the table above).
- **Why not gpiozero's own distance class,** which Freenove's test uses: it waits for ever if no echo ever comes, and it keeps showing the last distance when echoes stop. Both are the opposite of "no reading". It also runs a thread that wakes 2,000 times a second.
- **No smoothing at first.** This week's bench check counts how often a reading at a fixed target is off by more than 2 cm. If that is more than 1 in 100, the middle one of the last three readings is shown instead.
- **The speed of sound is taken as 343 m/s** (20 °C). At 0 °C a true metre reads 3.5 cm long, at 35 °C 2.5 cm short. Indoors that is under the sensor's own error.
- **Sound at 40 kHz** is above what people hear and inside what dogs and cats hear. It pings ten times a second whenever the sensor is switched on. If that bothers a pet, the fix is to ping only while a screen is connected, as the camera already does.
- **`check` becomes the way to try the sensor,** in place of Freenove's `ultrasonic.py`: it pings for a second and shows the distance, "clear", or that no echo came.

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

- **The screen uses words and arrows, not signs,** so nobody has to remember that + pitch is nose down.
- **The robot's own level offset** (`level_deg` in `local.toml`) is taken off the screen's angles only. The raw and converted values are never changed by it.
- **The mounting entry is found this week** on the loose board, and checked again on the finished body. The chip's own drawing: seen from above with its dot at the top left, +x points right, +y away from you, +z up out of the chip. How the module sits in its socket, and the board in the body, is not written down anywhere that was found.
- **Freenove's code is no guide here:** its two files name the same two angles the opposite way round.

## The messages

`read_feedback()` returns `None` from a body with no sensors, as today. With sensors:

```
{"imu":   None, or {"t": seconds, "accel": (x, y, z), "gyro": (x, y, z), "temp_c": 31.2, "raw": (ax, ay, az, t, gx, gy, gz)},
 "range": None, or {"t": seconds, "state": "ok" or "clear", "cm": 43.2 or None}}
```

- A key is left out when its sensor is switched off, and is `None` when it is on but has no reading.
- The controller keeps the latest in `controller.feedback`, read at the start of every update. That is where a policy will read it, 50 times a second. Servos that report back will add their own key later.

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
| Distance | `["ok", cm]` with one decimal, or `["clear", 300]`: nothing within 300 cm |

- **An older page with a newer program:** it reads the entries it knows and ignores `sense`. Nothing else in the message changes.
- **A newer page with an older program:** no `sense` entry, so both chips stay hidden.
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
max_cm = 300               # beyond this it reads "clear" (stock uses 3 m too)
every_updates = 5          # one ping per this many updates: 10 a second
```

The numbers for the rests and the slow-call limit start as in the table above and are set from this week's measurements.

## Checked on the real board this week, with no legs

The Pi sits on the robot's board; the legs are not on. A loose board can prove that a reading is right and how long it takes. It can't give the level offset of the finished body, nor show how the readings behave while servos shake the board.

**How it runs without touching the folder the servo steps use:**

- The build's branch is copied to a second folder: `bash code/deploy.sh <user>@<the Pi's name>.local crab-sensors`. `~/crab-robot` stays on `main` until the sitting's servo steps are done.
- There it runs by hand with a pretend body and the real sensors: `python3 -m crab --sim --real-sensors --port 8081`. A pretend body has no servo boards and claims no pin, neither servo power (GPIO4) nor the buzzer (GPIO17). So this can't power a servo, whatever is pressed on the phone.
- The second folder gets a `local.toml` of its own: the PIN line copied from `~/crab-robot`, and the two sensors switched on.
- Only one session uses the Pi at a time, and the bench sitting comes first: each check below is run when that session says the Pi is free.

| Check | How | Pass |
|---|---|---|
| The chips answer | `python3 -m crab check` from the second folder. It names the motion sensor's chip and shows its tilt and how long 1,000 reads took; it pings the ultrasonic sensor for a second and shows what came back | both shown |
| Which chip axis is which | lay the board flat, then lower its front edge, then its right edge. `check` prints the raw pull along each chip axis | the `axes` entry is filled in, and the screen then says ↓ when the front is lowered and → when the right side is lowered |
| Tilt against a known angle | tape the board and a phone to the same stiff sheet (a clipboard, a book). Read the phone's own level and the app, at level and at about 10°, 20° and 30° each way, nose and side | within 2° of the phone after taking off the level reading |
| Distance against a tape measure | a flat book or box, square to the sensor, at 10, 20, 50, 100 and 200 cm; then nothing within 3 m | within 1 cm or 3 %, whichever is more; `ahead clear` for nothing in range. Out of 100 readings at each distance: how many are off by more than 2 cm. How long this sensor's echo lasts with nothing in range |
| No reading | in the second folder's `local.toml`, set the motion sensor's `address` to 0x69 and the echo pin to an unused one, and start again | both chips read `–`, the log says the sensor rests, and the loop line is as with the sensors off |
| The loop, with and without | two one-minute runs: sensors off, then on. Compare the loop lines | mean work time up by less than 1 ms; no more late updates than without |
| Both kinds of bus traffic | `python3 -m crab sense --seconds 120 --board-traffic`, with the robot program stopped: 50 times a second it reads the motion sensor and sends both servo boards the "no signal" message that `release` sends. It claims no pin. No servo gets power or a pulse | no failed message and no failed read in 6,000 updates |
| A recording for the tests | `python3 -m crab sense --record sensors_on_a_pi.json` during the tilt and distance checks, with the angles and distances typed in as it goes | the file is committed under `code/tests/data/`, and a test reads it |

**After the legs are on** (the bench sitting adds these to its checklist; they are not this design's to run):

- **The level offset is measured again,** with the robot standing on a level floor, and written to `local.toml`.
- **The loop with real servo messages:** sensors off, then on, robot on its box with the legs stepping in the air (step 10). The loop lines and the count of failed servo messages are compared.
- **A recording during the first walk** (step 11): how much the tilt wobbles, whether the ultrasonic sensor's readings change while the servos run, and whether the motion sensor ever loses its settings under servo load.
- **The mounting entry is checked** on the finished body: nose down reads ↓.

## When it reaches `main` and the Pi

**Owner's choice: pending.** Recommended:

- **Each part's pull request can merge once it is ready,** because the robot file ships with both sensors off: a robot that doesn't switch them on runs the loop it runs today, plus one `if` and the loop's own timing.
- **`~/crab-robot` on the Pi gets the sensor code only after this week's servo steps** (the first servo and the head, steps 1i and 1j) have reported. Until then the feature runs from `~/crab-sensors`.
- **The sensors stay off in `~/crab-robot`'s `local.toml` until the robot has walked** (step 11) with them off. Then they are switched on and the loop lines are compared. The first walk has one unknown fewer that way.
- The other way: hold every sensor pull request unmerged until step 11 has reported. `main` then stays as it is for longer, and the open pull requests have to be kept up to date with it.

## Tests

New behaviour comes with tests. Time is a number the tests move forward themselves; nothing sleeps for real.

| Test | What it checks |
|---|---|
| The walk comes first | Hypothesis makes up a drive and a pattern of sensor trouble (failing, slow, lost settings, stuck, wild, raising an error of any kind). The servo angles sent, update by update, must equal those of the same drive with the sensors off. No fault, no mode change, no event |
| Display only | with tilt at 80° and the distance at 2 cm, the robot stands, walks at the same speed and sits as with good readings |
| The motion sensor's driver | against stand-in chips that behave as their register maps say, register by register, as `test_hardware_pi.py` does for the servo boards: an MPU-6500 (awake at power-on, its own accelerometer filter) and an MPU-6050 (asleep at power-on); high byte first; each range's scale; an unknown identity is not used; a chip that resets itself mid-run is caught within a second and set up afresh |
| The rests | on a simulated clock: 5 misses rest the sensor; one slow call rests it; the rests double up to 30 s; a dead sensor is tried at most once per rest; a good read ends it |
| Axes and angles | known pulls give known angles in every quarter; the mounting entry turns chip axes into body axes; the level offset moves the screen's angles and nothing else |
| **A real recording from the Pi's own sensors** (`code/tests/data/sensors_on_a_pi.json`, as `xbox_pad_on_a_pi.json` is for the pad) | the recorded bytes, fed through the real driver, give the angles the phone's level showed, within 2°; the recorded edge times give the tape's distances; no 25 readings in a row are the same on the real chip, so the "stuck" rule can't fire on a healthy one |
| The ultrasonic sensor | on a simulated clock with a stand-in for the pins: edge times become distances; no rising edge is "none"; an echo past 3 m is "clear"; no ping while the echo is still high; a line high for over a second is "none"; pins held by another program leave "none" and the loop untouched |
| The state message | `sense` has the shapes in the table above; every other entry is unchanged with the sensors off |
| The page (`tests/js/`) | each row of the chips table; a state with no `sense` entry hides both chips; `test_app_js.py` runs the page against the robot's real messages, as now |
| The loop's own timing | on a simulated clock: the logged numbers match a made-up series of work times and late starts |
| `check` and `sense` | against stand-ins: `check` still moves nothing; `sense --board-traffic` sends only the no-signal message and claims no pin |

## The build, in parts

Four parts. Part 1 is small and comes first; parts 2, 3 and 4 start from part 1's branch and can run side by side, each in its own session and on its own branch. Each brief below is complete with this file beside it.

For every part: read `CLAUDE.md` first. Tests through the rig lock on the owner's Mac. Commit and push at each passing milestone. Timing tests run on simulated time. Nothing on the Pi without asking the bench sitting's session first. Only open-source libraries, and nothing copied from Freenove's folder. Draft pull request, CI Auto-fix, `/architect:review quick` before it is marked ready; the owner merges.

### Part 1: the path, with pretend readings

- **Goal:** a reading can travel from a body to the state message, and the loop times itself. No real sensor yet.
- **Files:**
  - `code/crab/hardware/__init__.py`: the `read_feedback()` contract above.
  - `code/crab/hardware/sensors.py`, new: the container with one slot per sensor, both empty, and the rule for rests and slow calls. It is the only thing that calls a sensor.
  - `code/crab/hardware/sim.py`: pretend readings, with `--sim-tilt` and `--sim-range` beside `--sim-volts`.
  - `code/crab/controller.py`: the read at the start of the update inside a catch-all, `controller.feedback`, the half-second average, the `sense` entry, the loop's timing line.
  - `code/crab/model.py` and the robot file: the `[sensors]` settings and the conventions.
  - `code/crab/__main__.py`: `--real-sensors` with `--sim`, and the bench command `sense`, which prints whatever the container's sensors give, twice a second, and can record it (`--record`).
  - `software.md`: the message table and the new command.
- **Tests:** "the walk comes first" and "display only" with a stand-in sensor; the rests; the state message's shapes; the loop's timing line.
- **Bench check:** none on the board. On the Mac, `--sim --sim-tilt 3,-2 --sim-range 43` shows the entry in the page's messages.
- **Done:** tests green; parts 2 to 4 can start from this branch. It tells the steward at once when the branch has the state message, since part 4 waits only for that.

### Part 2: the motion sensor

- **Starts from:** part 1's branch.
- **Goal:** the real tilt in the state message, the time it costs, and a recording.
- **Files:** `code/crab/hardware/mpu.py`, new (identity, set-up, one read, the once-a-second look, conversion; the facts are in ["Facts"](#facts-and-where-they-come-from)); a combined write-then-read for `LinuxI2C` in `hardware/pi.py`; one line in `sensors.py` to fill its slot; the motion sensor's lines of `check`; `sense --board-traffic`; tests, and the two stand-in chips.
- **Tests:** the driver against the stand-in chips; axes and angles; the recording.
- **Bench check** (this week, from `~/crab-sensors`, when the sitting says the Pi is free): for the motion sensor, the rows "the chips answer", "which chip axis is which", "tilt against a known angle", "no reading", "the loop, with and without", "both kinds of bus traffic" and the recording. It fills in `axes` in the robot file.
- **Done:** tests green, the bench rows have their numbers in the pull request, and the recording is committed with the test that reads it.

### Part 3: the ultrasonic sensor

- **Starts from:** part 1's branch.
- **Goal:** the real distance in the state message, from calls that never wait.
- **Files:** `code/crab/hardware/ranger.py`, new; one line in `sensors.py` to fill its slot; the ultrasonic lines of `check`; `python3-libgpiod` in `setup_pi.sh` if the Pi doesn't have it; tests with a stand-in for the pins.
- **First, before the rest:** a ten-line trial on the Pi, when the sitting allows: do the edges and their times arrive through libgpiod while gpiozero holds its own two pins in the same program, and how long do the calls take? If not, the fallback is a thread of its own that waits for the edges through the same library, and this file's tables are corrected in the same pull request.
- **Tests:** the ultrasonic sensor's row above; `close()` frees the pins.
- **Bench check** (after the sitting's step 1d has shown the sensor works): distance against the tape, "clear", "no reading", and the loop lines with this sensor on. The edge times at the taped distances go into the recording file.
- **Done:** tests green, the bench rows have their numbers.

### Part 4: the page

- **Starts from:** part 1's branch, once it has the state message.
- **Goal:** the two chips, as the owner chose.
- **Files:** `code/web/index.html`, `app.js`, `style.css`, `code/tests/js/`, `test_app_js.py`, the screen's notes in `design.md`.
- **Tests:** the page's row above.
- **Bench check:** the owner reads both chips on a phone held in one hand, first with pretend readings, then from `~/crab-sensors` once parts 2 and 3 are in. Both phones.
- **Done:** tests green, and the owner has said the chips read well.

### Together

When parts 2, 3 and 4 are green, their branches are merged in a throwaway copy (the owner's script for it), the tests run there, and that copy goes to `~/crab-sensors`. The owner then sees both real readings on the phone. That is this week's goal.

## Not decided, or not known

- **How the board sits in the body,** and so the mounting entry: found by tilting, this week and again on the finished body.
- **Whether the echo reaches the Pi's pin at 5 V or 3.3 V.** Freenove publishes no drawing of the board. Their kit is made to be wired this way, and the bench sitting has been told how to check it with a multimeter.
- **Whether this chip is a real MPU-6500 or a look-alike.** The identity can't say. The tilt check, and a temperature near the room's, are the evidence.
- **How this ultrasonic sensor behaves with nothing in range:** 38 ms is often quoted, others measured about 200 ms, and some copies never let go. This week's check times it.
- **How the readings behave while servos run:** electrical noise on the echo line, shake on the motion sensor, dips in the chip's supply. Only the built robot can say.
- **Whether half a second is the right average for the screen** once the robot walks.
- **Whether the 14 bytes come from one sampling moment** on an MPU-6500. The MPU-6050's papers promise it; the MPU-6500's don't mention it.
- **The ranges and filters suit the screen.** A policy may want others; they are settings. MicroDuck's training allows for 0 to 20 ms of delay, and the MPU-6500's accelerometer filter at 20 Hz uses 19.8 ms of that; at 41 Hz it is 11.8 ms.
- **Turn-rate offset** (a still sensor reads a small turn rate, typically up to 5 °/s here) is left in the values. MicroDuck's training doesn't allow for one, so a policy will need it measured at rest and taken off. Nothing here does.

## Found on the way

Not part of this design, and reported to the steward for the coordinator:

- **A hung I2C bus may take 5 s to cut servo power, not 0.5 s.** The rule "a servo board stops answering: servo power off after 0.5 s" counts 25 failed messages. That is 0.5 s when each fails at once, as it does when a board doesn't answer. The research found that this Pi's bus driver has the kernel's default time-out of 1 s per message, which is how long a message would take to fail if the clock line were held low. The loop would then tell systemd it is alive only every 25 s, so systemd's 5 s watchdog would end the program and run `release` first. Read from the kernel's and this program's code; not tried. A shorter time-out for the whole bus would fix it, and is a change to a stop rule, with its own table.

## Facts, and where they come from

Researched on 23 December 2026. Read in the source unless marked. Nothing was copied from Freenove's code.

| Fact | Source |
|---|---|
| This robot's motion sensor answers 0x70 at register 0x75; the bus driver is `i2c_designware`, at 400 kHz; the Pi has gpiozero 2.0.1 and lgpio 0.2.2 | read on the Pi by the bench sitting, 23 December 2026 |
| 0x70 = MPU-6500, 0x68 = MPU-6050, 0x71 = MPU-9250 | MPU-6500 register map (RM-MPU-6500A-00, rev. 2.1) p. 44; MPU-6050 register map (RM-MPU-6000A, rev. 4.0) p. 46; the Linux kernel's `inv_mpu_iio.h` |
| Both chips: wake and clock = 0x01 to register 0x6B; turn-rate range in 0x1B (0x08 = ±500 °/s, 65.5 counts per °/s); acceleration range in 0x1C (0x08 = ±4 g, 8,192 counts per g); 14 bytes from 0x3B: acceleration x, y, z, temperature, turn rate x, y, z, each 16 bits, signed, high byte first | both register maps |
| MPU-6500: awake at power-on (0x6B = 0x01); the accelerometer's filter is register 0x1D, the gyro's 0x1A; setting 4 = 20 Hz (delay 9.9 ms gyro, 19.8 ms accelerometer), setting 3 = 41 Hz (5.9 and 11.8 ms); temperature = raw / 333.87 + 21 °C; usable 100 ms after power-up at most | MPU-6500 register map pp. 10, 14, 15, 33; datasheet (PS-MPU-6500A-01, rev. 1.3) |
| MPU-6050: asleep at power-on (0x6B = 0x40); one filter register, 0x1A, for both; setting 4 = about 20 Hz (8.3 and 8.5 ms); temperature = raw / 340 + 36.53 °C | MPU-6050 register map pp. 9, 13; datasheet (PS-MPU-6000A, rev. 3.4) |
| After a reset an MPU-6500 is awake at ±250 °/s and ±2 g with its filters off, so only reading a setting back shows it | worked out from the reset values in the register map; not tried |
| The chip's axes: seen from above with the dot at the top left, +x right, +y away, +z up; lying flat it reads +1 g on z | both datasheets (MPU-6500 p. 34, MPU-6050 p. 40) |
| A missing device fails at once with error 121; the default time-out is 1 s per message; the kernel runs one message at a time on a bus; `I2C_TIMEOUT` changes it for every device on the bus; a write and a read can go as one pair with `I2C_RDWR`, from Python's own `fcntl` and `ctypes` | the Raspberry Pi kernel's `i2c-core-base.c`, `i2c-designware-master.c`, `i2c-dev.c` (branch rpi-6.12.y) |
| One motion read is 17 bytes of 9 bits: 0.39 ms at 400 kHz | arithmetic |
| The ultrasonic sensor: HC-SR04, trigger GPIO27, echo GPIO22, on the head; Freenove's test uses gpiozero's distance class with a limit of 3 m | Freenove's `ultrasonic.py` and tutorial (their commit b7d228c) |
| HC-SR04: trigger at least 10 µs; echo 58 µs per cm; 2 to 400 cm; a 15° beam; over 60 ms between pings; 5 V | its datasheet (the copy at SparkFun) |
| gpiozero's distance class waits for ever with no echo, and keeps its last value when echoes stop; its edge watching wakes a thread 2,000 times a second | gpiozero 2.0.1's source and its issue 1071; lgpio's source |
| libgpiod keeps each edge with the kernel's time until asked, and asking with a wait of zero returns at once | libgpiod's Python bindings (2.2.1 is in Debian Trixie; not yet confirmed on this Pi) |
| MicroDuck's policies take the turn rate in rad/s and the projected gravity as a unit vector, (0, 0, −1) upright, in a frame with x forward, y left, z up, at 50 Hz; training allows 0 to 20 ms of delay and no turn-rate offset | pollen-robotics/microduck (`duck-control/src/imu.rs`, `obs.rs`) and microduck_rl (`microduck_velocity_env_cfg.py`) |
| Licences: gpiozero BSD-3-Clause, lgpio Unlicense, libgpiod's Python bindings LGPL-2.1-or-later (used as the system's package, not copied in); Freenove's code CC BY-NC-SA 3.0, so none of it is used | each project's licence file |
