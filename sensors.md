# Tilt and distance on the screen: the kit's two sensors

A design, asked for by the owner on 23 December 2026 as the first step of feature 4 in [roadmap.md](roadmap.md) ("Feeling what the robot feels"). **Nothing here is built yet.** The build's parts are at the end, each written as the brief for a fresh session.

Other files: [design.md](design.md) (how the robot is driven) · [software.md](software.md) (the code and the messages) · [bench-test.md](bench-test.md) (the bench steps)

## The design in a few lines

- **What you see:** the app shows how far the robot leans (two angles: nose up or down, left or right) and how far away the nearest thing in front of the head is.
- **Where from:** the motion sensor on the robot's board (an MPU6050) and the kit's ultrasonic sensor on the head (an HC-SR04). The kit has both; nothing is bought.
- **Display only.** Nothing stops, slows or refuses because of these readings. ["Display only"](#display-only) says what would have to be true first.
- **The walk comes first.** A sensor that is missing, slow or wrong shows "no reading", and the robot walks exactly as before. A test holds the program to that: the servo angles sent must be the same with the sensors working, broken or off.
- **How they are read:** the motion sensor once per update, inside the 50 Hz loop, as one short read (about half a millisecond). The ultrasonic sensor by a thread of its own, ten times a second, because one echo can take up to 38 ms; the loop only picks up its last answer.
- **Where they travel:** sensor → `read_feedback()` → the controller → a new `sense` entry in the state message → the page. An older page ignores the entry. A newer page shows nothing when an older program doesn't send it.
- **Off until switched on.** The robot file ships with both sensors off. A robot's own `local.toml` switches them on. So the code that first powers a servo, and later first walks, reads no sensor.
- **This week, with no legs:** the build's branch is copied to a second folder on the Pi and run by hand with a pretend body and the real sensors. `~/crab-robot` stays on `main`.
- **For later:** the axes, signs and units are chosen once, here and in the robot file, in the form a learned walking policy reads them. The raw values stay reachable. No filter and no policy is built now.

## What the owner sees

**Owner's choice: pending** (asked on 23 December 2026). Recommended: two more chips in the top bar, the app's existing place for readings.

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

1. **The level offset is measured on the finished body,** standing on a floor known to be level. A loose board can't give it.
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
| is missing or doesn't answer (motion sensor: the read fails at once) | counts a miss. After 5 in a row it rests the sensor: no reads for 1 s, then one try, then 2 s, 4 s… up to 30 s | `tilt –` once the last good reading is 0.5 s old |
| answers slowly (a read over 5 ms; a healthy one takes about 0.5 ms) | rests the sensor at once, as above. One slow read per rest is the most the loop ever pays | `tilt –` |
| reads all zeros, or the same bytes 25 times running (asleep after a dip in its supply, or stuck) | counts as no reading, rests the sensor, and sets it up afresh on the next try | `tilt –` |
| gives one wild value | stores it. Nothing acts on it. The screen's angle is an average over half a second | a short wobble |
| reports a pull far from 1 g on average (shaken, dropped, or a wrong setting) | stores it | `tilt –`: an angle worked out from it would be wrong |
| comes back after a gap | the next good reading counts at once | the numbers |
| ultrasonic: no echo line at all (not plugged in, pin in use by another program) | nothing: the loop never waits for this sensor | `ahead –` |
| ultrasonic: nothing in range | nothing | `ahead clear` |
| ultrasonic: its thread stops or hangs | nothing. Its last answer is 0.5 s old at most before it counts as none | `ahead –` |
| any error inside the sensor code itself (a bug) | caught where the loop calls it, logged once, counted as no reading. It never reaches the rule "any error inside the control loop: servo power off" | `tilt –` / `ahead –` |

**What this adds to the loop's time.** This is a change to the loop's timing, so it goes to the steward for the coordinator with this table before the first file.

| | Added per update | Worst case |
|---|---|---|
| Sensors switched off (the robot file's default) | one `if` | the same |
| Motion sensor on, healthy | one I2C read of 14 bytes at 400 kHz: about 0.4 ms on the wire, 0.5 ms with Python around it (to be measured). Today an update's I2C traffic is about 3 ms | — |
| Motion sensor missing | one failed read of about 0.1 ms, five times, then one per rest | the same |
| The I2C bus itself stuck | one read that waits for the kernel's time-out, once per rest (at most every 30 s after a minute) | the kernel's time-out. A stuck bus also stops the servo boards, and the existing rule then cuts servo power within 0.5 s |
| Ultrasonic sensor on | reading one variable | the same. Its thread sleeps while it waits for an echo |

- **Why the motion sensor is read inside the loop and not by a thread:** every device on the bus takes its turn in the kernel, so a thread's read would still make a servo message wait, at a moment nobody chose. Read in the loop, it costs the same half millisecond at the same point of every update, and a later policy gets one reading per update, taken at a known time.
- **What can't be ruled out:** the motion sensor's reads share the bus with the servo messages. If the chip ever held the bus, the servo boards would be cut off too. Reading it adds traffic to the bus, not a new way to hang it, but only the bench can show how the bus behaves with both.
- **How the added time is measured on the Pi.** The loop times itself: for each update, how long its work took and how late it started. Once a minute, and when it exits, it logs one line: updates, mean and longest work time, the number that started more than 5 ms late, the mean and longest sensor read, the number of rests, and the count of failed servo messages. Two one-minute runs, sensors off and then on, give the difference. This costs two clock reads per update.

## How each sensor is read

### The motion sensor (MPU6050, I2C address 0x68)

- **Set up once,** and again after every rest: wake it (it powers up asleep), choose the turn-rate range (±500 °/s), the acceleration range (±4 g) and the chip's own low-pass filter (about 20 Hz, so that 50 readings a second don't alias). It is checked by reading the settings back.
- **One read per update:** 14 bytes in one go, which the chip takes from one sampling moment: acceleration x, y, z, temperature, turn rate x, y, z.
- **Turned into the body's frame** with the mounting entry of the robot file (which chip axis is the body's x, y, z), and into the units below.
- **Nothing else.** No fusion of turn rate and gravity, no bias correction, no step counting. The chip's own filter is a setting, and the screen's half-second average is for the eye only.

### The ultrasonic sensor (HC-SR04: trigger on GPIO27, echo on GPIO22)

- **A thread of its own** sends a 10 µs trigger pulse ten times a second, then times the echo pulse. The time is taken from the kernel's own time stamps of the two edges, so it doesn't depend on when Python gets to run.
- **Three answers:** a distance; "clear" (the echo pulse ran its full length: nothing within range); or none (the echo line never rose: nothing plugged in, or the pin is held by another program).
- **The loop reads one variable:** the thread's last answer and its time. Older than 0.5 s counts as none.
- **No smoothing at first.** This week's bench check counts how often a reading at a fixed target is off by more than 2 cm. If that is more than 1 in 100, the thread reports the middle one of its last three readings.
- **Sound at 40 kHz** is above what people hear and inside what dogs and cats hear. It pings ten times a second whenever the sensor is switched on. If that bothers a pet, the fix is to ping only while a screen is connected, as the camera already does.

## Axes, signs and units

Chosen once, for the screen and for a later policy. They go into the robot file, beside the frame it already defines (x forward, y left, z up, from the middle of the body).

| Value | Unit | Meaning |
|---|---|---|
| `gyro` | rad/s | turn rate about the body's x, y and z, right-hand rule: + about x rolls the left side up, + about y dips the nose, + about z turns left |
| `accel` | m/s² | what the sensor feels along the body's x, y and z. Standing still and level: (0, 0, +9.81) |
| which way is down | no unit | `-accel` scaled to length 1, while standing still: (0, 0, −1) when level. Walking policies call this the projected gravity |
| `tilt` (for the screen) | degrees | pitch, then roll, by the same right-hand rule: pitch + = nose down, roll + = left side up. Pitch = atan2(−ax, √(ay² + az²)), roll = atan2(ay, az), on the half-second average of `accel` |
| `range` (for the screen) | cm | from the face of the ultrasonic sensor, along the way the head points |
| `raw` | counts | the seven numbers as the chip gave them, in the chip's own axes |

- **The screen uses words and arrows, not signs,** so nobody has to remember that + pitch is nose down.
- **The robot's own level offset** (`level_deg` in `local.toml`) is taken off the screen's angles only. The raw and converted values are never changed by it.
- **The mounting entry is found this week** on the loose board, and checked again on the finished body: how the board sits in the body is taken from Freenove's assembly pictures until then.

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
gyro_range_dps = 500
accel_range_g = 4
filter_hz = 20             # the chip's own low-pass filter
show_smooth_s = 0.5        # the screen's angles are an average over this long
level_deg = [0.0, 0.0]     # this robot's reading when it stands level: taken off the screen's angles

[sensors.range]            # the ultrasonic sensor on the head
enabled = false
trigger_pin = 27           # GPIO (stock)
echo_pin = 22              # GPIO (stock)
max_cm = 300               # beyond this it reads "clear"
every_s = 0.1
```

The numbers for the rests and the slow-read limit start as in the table above and are set from this week's measurements.

## Checked on the real board this week, with no legs

The Pi sits on the robot's board; the head and the legs are not on. A loose board can prove that a reading is right and how long it takes. It can't give the level offset of the finished body, nor show how the readings behave while servos shake the board.

**How it runs without touching the folder the servo steps use:**

- The build's branch is copied to a second folder: `bash code/deploy.sh <user>@<the Pi's name>.local crab-sensors`. `~/crab-robot` stays on `main` until the sitting's servo steps are done.
- There it runs by hand with a pretend body and the real sensors: `python3 -m crab --sim --real-sensors --port 8081`. A pretend body has no servo boards and no servo power pin, so this can't power a servo, whatever is pressed on the phone.
- Only one session uses the Pi at a time, and the bench sitting comes first: each check below is run when that session says the Pi is free.

| Check | How | Pass |
|---|---|---|
| The chips answer | `python3 -m crab check` from the second folder. It names the motion sensor and shows its tilt and its read time; it shows the ultrasonic sensor's distance, or says that no echo line was seen | both shown |
| Which chip axis is which | lay the board flat, then stand it on its front edge, then on its left edge. `check` prints the raw pull along each chip axis | the `axes` entry is filled in, and the screen then says "nose down" when the front is lowered and "←" when the left side is lowered |
| Tilt against a known angle | tape the board and a phone to the same stiff sheet (a clipboard, a book). Read the phone's own level and the app, at level and at about 10°, 20° and 30° each way, nose and side | within 2° of the phone after taking off the level reading |
| Distance against a tape measure | a flat book or box, square to the sensor, at 10, 20, 50, 100 and 200 cm; then nothing within 3 m | within 1 cm or 3 %, whichever is more; `ahead clear` for nothing in range. Out of 100 readings at each distance: how many are off by more than 2 cm |
| No reading | in the second folder's `local.toml`, set the motion sensor's `address` to 0x69 and the echo pin to an unused one, and start again | both chips read `–`, the log says the sensor rests, and the loop line is as with the sensors off |
| The loop, with and without | two one-minute runs: sensors off, then on. Compare the loop lines | mean work time up by less than 1 ms; no more late updates than without |
| Both kinds of bus traffic | `python3 -m crab sense --seconds 120 --board-traffic`, with the robot program stopped: 50 times a second it reads the motion sensor and sends both servo boards the "no signal" message that `release` sends. No servo gets power or a pulse | no failed message and no failed read in 6,000 updates |
| A recording for the tests | `python3 -m crab sense --record sensors_on_a_pi.json` during the tilt and distance checks, with the angles and distances typed in as it goes | the file is committed under `code/tests/data/`, and a test reads it |

**After the legs are on** (the bench sitting adds these to its checklist; they are not this design's to run):

- **The level offset is measured again,** with the robot standing on a level floor, and written to `local.toml`.
- **The loop with real servo messages:** sensors off, then on, robot on its box with the legs stepping in the air (step 10). The loop lines and the count of failed servo messages are compared.
- **A recording during the first walk** (step 11): how much the tilt wobbles, and whether the ultrasonic sensor's readings change while the servos run.
- **The mounting entry is checked** on the finished body: nose down reads nose down.

## When it reaches `main` and the Pi

**Owner's choice: pending.** Recommended:

- **Each part's pull request can merge once it is ready,** because the robot file ships with both sensors off: a robot that doesn't switch them on runs the loop it runs today, plus one `if`.
- **`~/crab-robot` on the Pi gets the sensor code only after this week's servo steps** (the first servo and the head, steps 1i and 1j) have reported. Until then the feature runs from `~/crab-sensors`.
- **The sensors stay off in `~/crab-robot`'s `local.toml` until the robot has walked** (step 11) with them off. Then they are switched on, the loop lines are compared, and the first walk has had one unknown fewer.
- The other way: hold every sensor pull request unmerged until step 11 has reported. `main` then stays as it is for longer, and the open pull requests have to be kept up to date with it.

## Tests

New behaviour comes with tests. Time is a number the tests move forward themselves; nothing sleeps for real.

| Test | What it checks |
|---|---|
| The walk comes first | Hypothesis makes up a drive and a pattern of sensor trouble (failing, slow, zeros, stuck, wild, raising an error of any kind). The servo angles sent, update by update, must equal those of the same drive with the sensors off. No fault, no mode change, no event |
| Display only | with tilt at 80° and the distance at 2 cm, the robot stands, walks at the same speed and sits as with good readings |
| The motion sensor's driver | against a stand-in chip that behaves as the datasheet says, register by register, as `test_hardware_pi.py` does for the servo boards: asleep at power-on, big-endian values, the ranges' scale factors; a chip that resets itself mid-run is set up afresh |
| The rests | on a simulated clock: 5 misses rest the sensor; one slow read rests it; the rests double up to 30 s; a dead sensor is tried at most once per rest; a good read ends it |
| Axes and angles | known pulls give known angles in every quarter; the mounting entry turns chip axes into body axes; the level offset moves the screen's angles and nothing else |
| **A real recording from the Pi's own sensors** (`code/tests/data/sensors_on_a_pi.json`, as `xbox_pad_on_a_pi.json` is for the pad) | the recorded bytes, fed through the real driver, give the angles the phone's level showed, within 2°; the recorded echo times give the tape's distances; no 25 readings in a row are the same on the real chip, so the "stuck" rule can't fire on a healthy one |
| The ultrasonic thread | on a simulated clock with stand-in pins: echo times become distances; no rising edge is "none"; a full-length echo is "clear"; an answer older than 0.5 s is none; a thread that dies leaves "none" and the loop untouched |
| The state message | `sense` has the shapes in the table above; every other entry is unchanged, byte for byte, with the sensors off |
| The page (`tests/js/`) | each row of the chips table; a state with no `sense` entry hides both chips; `test_app_js.py` runs the page against the robot's real messages, as now |
| The loop's own timing | on a simulated clock: the logged numbers match a made-up series of work times and late starts |
| `check` and `sense` | against stand-ins: `check` still "moves nothing"; `sense --board-traffic` sends only the no-signal message and never touches the servo power pin |

## The build, in parts

Four parts. Part 1 is small and comes first; parts 2, 3 and 4 start from part 1's branch and can run side by side, each in its own session and on its own branch. Each brief below is complete with this file beside it.

For every part: read `CLAUDE.md` first. Tests through the rig lock on the owner's Mac. Commit and push at each passing milestone. Timing tests run on simulated time. Nothing on the Pi without asking the bench sitting's session first. Draft pull request, CI Auto-fix, `/architect:review quick` before it is marked ready; the owner merges.

### Part 1: the path, with pretend readings

- **Goal:** a reading can travel from a body to the state message, and the loop times itself. No real sensor yet.
- **Files:** `code/crab/hardware/__init__.py` (the `read_feedback()` contract above), `code/crab/hardware/sim.py` (pretend readings; `--sim-tilt` and `--sim-range` beside `--sim-volts`), a new `code/crab/hardware/sensors.py` (the container with one slot per sensor, both empty, and the rule for rests and slow reads), `code/crab/controller.py` (read at the start of the update inside a catch-all, `controller.feedback`, the half-second average, the `sense` entry, the loop's timing line), `code/crab/model.py` and the robot file (the `[sensors]` settings and the conventions), `code/crab/__main__.py` (`--real-sensors` with `--sim`), `software.md` (the message table).
- **Tests:** "the walk comes first" and "display only" with a stand-in sensor; the rests; the state message's shapes; the loop's timing line.
- **Bench check:** none on the board. On the Mac, `--sim --sim-tilt 3,-2 --sim-range 43` shows the entry in the page's messages.
- **Done:** tests green; parts 2 to 4 can start from this branch. It tells the steward at once when the branch has the state message, since part 4 waits only for that.

### Part 2: the motion sensor

- **Starts from:** part 1's branch.
- **Goal:** the real tilt in the state message, the time it costs, and a recording.
- **Files:** a new `code/crab/hardware/mpu6050.py` (set-up, one read, conversion; the facts are in ["Facts"](#facts-and-where-they-come-from)), one line in `sensors.py` to fill its slot, the motion sensor's lines of `check`, the new bench command `sense` (with `--record` and `--board-traffic`), tests, and the stand-in chip.
- **Tests:** the driver against the stand-in chip; axes and angles; the recording.
- **Bench check** (this week, from `~/crab-sensors`, when the sitting says the Pi is free): the first three rows of the table above for the motion sensor, "no reading", "the loop, with and without", "both kinds of bus traffic" and the recording. It fills in `axes` in the robot file.
- **Done:** tests green, the bench rows have their numbers in the pull request, and the recording is committed with the test that reads it.

### Part 3: the ultrasonic sensor

- **Starts from:** part 1's branch.
- **Goal:** the real distance in the state message, from a thread the loop never waits for.
- **Files:** a new `code/crab/hardware/ranger.py`, one line in `sensors.py` to fill its slot, the ultrasonic lines of `check`, tests with stand-in pins.
- **Tests:** the ultrasonic thread's row above; `close()` ends the thread and frees the pins.
- **Bench check** (after the sitting's step 1d has shown the sensor works with Freenove's program): distance against the tape, "clear", "no reading", and the loop lines with this sensor on. Its echo times at the taped distances go into part 2's recording file, or its own.
- **Done:** tests green, the bench rows have their numbers.

### Part 4: the page

- **Starts from:** part 1's branch, once it has the state message.
- **Goal:** the two chips, as the owner chose.
- **Files:** `code/web/index.html`, `app.js`, `style.css`, `code/tests/js/`, `test_app_js.py`, the Controls or screen notes in `design.md`.
- **Tests:** the page's row above.
- **Bench check:** the owner reads both chips on a phone held in one hand, first with pretend readings, then from `~/crab-sensors` once parts 2 and 3 are in. Both phones.
- **Done:** tests green, and the owner has said the chips read well.

### Together

When parts 2, 3 and 4 are green, their branches are merged in a throwaway copy (the owner's script for it), the tests run there, and that copy goes to `~/crab-sensors`. The owner then sees both real readings on the phone. That is this week's goal.

## Not decided, or not known

- **How the board sits in the body,** and so the mounting entry: read from pictures until the body is built.
- **How the readings behave while servos run:** electrical noise on the echo line, shake on the motion sensor. Only the built robot can say.
- **Whether half a second is the right average for the screen** once the robot walks.
- **The motion sensor's ranges and filter** suit the screen. A policy may want others; they are settings.
- **Turn-rate bias** (a still sensor reads a small turn rate) is left in the values. A policy's training usually allows for it; nothing here corrects it.

## Facts, and where they come from

To be filled in from the research notes before this design is marked ready.
