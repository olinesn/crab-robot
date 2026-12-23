# Driving the Freenove hexapod from an Xbox pad and a phone

The kit's own server walks one whole fixed step for each command it receives, so the robot can't change direction mid-step or walk and turn at once. This replaces it with one program on the Pi that owns the servos and walks continuously: speed and direction follow the sticks at every moment. The Xbox pad and the phone app both send the same small message ("walk this way, look that way"), and the program decides who is driving.

Other files: [software.md](software.md) (code, how to run, what is tested) · [bench-test.md](bench-test.md) (first power-up) · [roadmap.md](roadmap.md) (later features) · [code/](code/)

## How it connects

```mermaid
flowchart LR
  PAD["Xbox controller"]
  subgraph Phone["phone: iPhone or Android"]
    APP["driving page in the browser<br/>touch sticks, video, buttons"]
  end
  subgraph Robot["on the robot"]
    subgraph Pi["Raspberry Pi 5: python3 -m crab"]
      PADR["pad reader"]
      WEB["web server<br/>the page, /ws, /video.mjpg"]
      CTL["controller, 50 times a second:<br/>picks the driver, walks,<br/>aims the head, watches the cells"]
    end
    PCA["2 x PCA9685 servo boards"]
    SERVOS["18 leg servos + 2 head servos"]
    ADC["ADS7830 battery reader"]
    CAM["OV5647 camera on the head"]
  end
  PAD -. "Bluetooth, paired to the Pi" .-> PADR
  PAD -. "or Bluetooth, paired to the phone" .-> APP
  APP -. "Wi-Fi: sticks and buttons (WebSocket)" .-> WEB
  WEB -. "Wi-Fi: state 10 x a second, video (MJPEG)" .-> APP
  PADR -- intent --> CTL
  WEB -- intent --> CTL
  CTL -- "I2C: 2 messages per update" --> PCA
  PCA --> SERVOS
  ADC -- I2C --> CTL
  CAM --> WEB
```

- The pad works either way round: paired to the **Pi** (works with no phone and no Wi-Fi), or paired to the **phone** (the page reads it and passes it on).
- The phone needs only a browser on the same Wi-Fi as the robot. See "Why a web page" below.

## Controls

| Action | Xbox pad | Phone screen | Keyboard |
|---|---|---|---|
| Walk forward/back and side to side | left stick | left half: a stick appears under your thumb | W A S D |
| Aim the head camera | right stick (press it to centre) | right half ("centre head" button) | arrows (H centres) |
| Turn the body | LT / RT | hold ⟲ / ⟳ | Q / E |
| Stand up / sit down | A or Menu | the big button | Space |
| **STOP: servos off at once** | **B** | **STOP** | **Esc** |
| Next gait | X | "gait" button | G |
| Follow camera on/off | Y | "follow camera" | C |
| Slower / faster | LB / RB | speed − + | − = |
| Body lower / higher | D-pad down / up | height − + | F / R |

- **Why turning is on the triggers:** the left stick walks in both directions and the right stick aims the camera, as asked, which uses all four stick axes.
- **Follow camera** is the two-thumb way to go anywhere: "forward" becomes where the camera is looking, and the body turns to keep up with the head (it starts turning once the head is 15° off centre).
- STOP drops the robot onto its belly, a fall of two or three centimetres. That is the point: it is the one control that never waits.
- The pad rumbles, the phone buzzes and the screen says what happened: stood, stopped, cells low, fault. iPhones don't let a web page vibrate the phone or a pad paired to it; a pad paired to the Pi rumbles with any phone.

## The kit, as read from Freenove's code

Hardware numbers come from Freenove's server code (`control.py`, `servo.py`, `adc.py`, March 2026). None of their code is copied here: it is licensed CC BY-NC-SA 3.0, and only the facts below were taken.

| Part | Fact |
|---|---|
| Connection board | V1.0 or V2.0. Freenove's code treats both the same for everything used here (servos, cells, servo power, buzzer); only the LED strip differs. Re-read on 22 December 2026 |
| Servo boards | two PCA9685: channels 0–15 at I2C address 0x41, 16–31 at 0x40; 50 Hz; servo angle 0–180° = pulse 500–2500 µs |
| Leg | hip turn axis → hip lift axis 33 mm, → knee 90 mm, → foot tip 110 mm |
| Leg servo channels (turn, lift, knee) | RF 15, 14, 13 · RM 12, 11, 10 · RR 9, 8, 31 · LR 22, 23, 27 · LM 19, 20, 21 · LF 16, 17, 18 |
| Head | channel 1 turns left/right, channel 0 tilts up/down. Their `servo.py` leaves both powered when it ends: it lets go of channels 8–31 only |
| Servo power | GPIO4: low = on, high = off |
| Buzzer | GPIO17 |
| Battery reader | ADS7830 at 0x48: channel 0 = servo cells, channel 4 = Pi cells (to be confirmed, bench step 3) |
| Motion sensor | An MPU-6500 at I2C address 0x68, where Freenove's papers say MPU6050. It gives 0x70 as its identity (read on 23 December 2026), which its register map lists for the MPU-6500; an MPU6050 gives 0x68. The program reads either, but has not yet run on the real chip. How the chip sits in the body (`axes` in the robot file) is a guess until the bench check |
| Ultrasonic sensor | HC-SR04: trigger on GPIO27, echo on GPIO22 (`ultrasonic.py`). The program can read it (`hardware/ranger.py`), switched off as shipped; not yet tried on the real sensor |
| Cells | four 18650, unprotected, flat-top: two for the Pi (switch S1, "CTRL") and two for the servos (S2, "LOAD"); 7–8.4 V per pair |
| Not published | servo model, torque and speed; camera field of view; weight |

Not used by this software yet: the LED board. The way from the two sensors to the screen is built, and so is the code that reads them both, switched off as shipped. Neither has been tried on the real sensor yet ([sensors.md](sensors.md)).

## How one update works (50 times a second)

1. **Buttons** that arrived since the last update are carried out (stand, STOP, speed…).
2. **Who is driving?** Every device sends an *intent*: forward, left, turn, pan, tilt, each from −1 to 1. Whoever first holds a stick keeps control until they let go. A device that sends nothing for 0.5 s counts as let go.
3. **The cells** are read twice a second and averaged over about 3 s, because servo load makes the reading dip.
4. **The walk** ([code/crab/gait.py](code/crab/gait.py)) turns "move at this speed" into where each foot should be:
   - A foot on the floor moves exactly against the body's motion, so it doesn't slide. Walking and turning blend, because each foot follows its own small arc.
   - A foot in the air is steered to where its next stance should start, and meets the floor moving at the floor's speed.
   - Speed builds up over 0.4 s, and is held back whenever a foot on the floor would otherwise be dragged out of reach before its next step.
   - When the sticks are let go, every foot returns to its rest spot and the legs stop.
5. **The joints** ([code/crab/kinematics.py](code/crab/kinematics.py)) are solved for each foot, then turned into servo angles with the kit's signs, the joint limits and this robot's calibration.
6. **The servos** get their angles: one I2C message per board, two in all, so every servo on a board changes at the same moment. At 400 kHz that takes about 3 ms (the kit's code sends four messages per servo). Ten times a second it also asks both boards whether they are still set up.

7. **The sensors** come last, when every servo has its angle: tilt and distance ahead, for the screen only. Not in an update whose servo message failed, and a sensor that fails is left alone for 1 s, then 2, 4 and up to 30. Whatever goes wrong there, the walk goes on. Both are switched off in the robot file.

**Frame and order.** x is forward, y is left, z is up, from the middle of the body. The joints have one fixed order, used everywhere: for each leg RF, RM, RR, LR, LM, LF its turn, lift and knee joint, then head pan, head tilt. The whole robot is described in one file, [code/config/freenove_big_hexapod.toml](code/config/freenove_big_hexapod.toml); a bigger body or more joints start there.

### Gaits and speeds

Top speeds follow from the settings in the robot file (longest step 70 mm). They are calculated, not measured on the robot.

| Gait | Legs in the air at once | Speed 1 | Speed 2 (default) | Speed 3 |
|---|---|---|---|---|
| tripod | 3 | 11.5 cm/s | 15.9 cm/s | 20.5 cm/s |
| ripple | 2 | 7.0 cm/s | 9.7 cm/s | 12.5 cm/s |
| wave | 1 | 2.8 cm/s | 3.9 cm/s | 5.0 cm/s |

- Turning on the spot: 28, 39 and 50 °/s in tripod.
- The fastest any servo is asked to turn on the tests' set drive (forward, left, turning and a mix) is about 210, 270 and 375 °/s at speeds 1, 2 and 3 (tripod, body 45 mm up). With the sticks moved about at random it is up to about 410 °/s at speed 3. With the body raised to its highest (100 mm), these become about 470 and 540 °/s at speed 3. **Whether the kit's servos keep up at speed 3 is unknown**: their speed isn't published. Bench step 11 answers it.
- If feet scuff as they land, set `dwell` in the robot file (0.08 to 0.12): feet then come straight down for the last few millimetres, at the cost of 25–40 % more servo speed.

## Tilt and distance on the screen

Two lines in the lower left corner of the video, and each reading as a picture too. All of it has a fixed place and size, so that no button moves while you drive:

| Line | Means |
|---|---|
| `tilt ↑2° ←1°` | the nose is 2° up and the left side 1° down. An angle that rounds to 0° is left out |
| `tilt level` | both angles are under 1° |
| `ahead 43 cm`, `ahead 1.2 m` | the nearest thing the sensor on the head heard in the last second |
| `ahead no echo` | the sensor works, and nothing came back. **That is not "clear":** it misses things that are soft, thin or slanted |
| `head sees 43 cm` | the same, with the head turned or tilted more than 15°, so it isn't ahead of the robot |
| `tilt –`, `ahead –` | the sensor is switched on but gives no usable reading |

- **The round dial is an artificial horizon,** for the tilt. Its line moves as the camera's picture does: nose down and it climbs, right side down and it tips to the left. The rungs are 10° apart. An empty ring means no usable reading.
- **The sight in the middle of the video** is for the distance, because the sensor points where the camera looks. Two brackets close in as the thing there gets nearer. The small marks are 1 m and 3 m. **No brackets means no echo, which is not "clear".** Without a reading, or without a picture, there is no sight.

A line and its picture are hidden while the sensor is switched off, as both are in the robot file. **Nothing stops, slows or refuses because of these readings.** [sensors.md](sensors.md) says why, and what would have to be true first.

## What stops the robot

| What happens | What the robot does | How soon |
|---|---|---|
| B on the pad, STOP on the screen, Esc | servo power off, servos limp | the next update (20 ms; about 0.1 s on a hung bus) |
| The driver lets go | feet go back to their rest spots, it stands still | within one step |
| The driver's messages stop: app closed, Wi-Fi gone, pad switched off | counts as let go | 0.5 s (`deadman_s`) |
| The phone locks, or another app comes to the front | the page sends "let go" | at once |
| A pad paired to the Pi is gone (out of radio range, no power) with a stick held: no news from it, and no answer when it is asked | counts as let go | 1.5 s (`pad_quiet_s`); standing still after about 2 s |
| A pad paired to the Pi connects, or answers again, with a stick or trigger held | it counts as let go until everything is let go once, for a quarter of a second; buttons work | at once |
| A pad paired to a phone reports nothing new at all with a stick held | counts as let go | 1.5 s (`pad_quiet_s`) |
| Nobody touches anything | sits down, servos off | 2 min (`idle_sit_s`) |
| Servo cells under 6.8 V | warning on screen, rumble, a short beep every 15 s | — |
| Servo cells under 6.4 V | sits down, refuses to stand, a long beep every 2 s | once the averaged reading is under 6.4 V: a few seconds |
| The cells can't be read (the battery reader stops answering, or gives under 4.0 V for the servo pair while the robot is up) | warning on screen, rumble, a beep at once and a short one every 15 s; refuses to stand. If it lasts, it sits down, servos off | warns after about 2 s (`unread_warn_s`), sits after about 10 s (`unread_sit_s`) |
| A servo board stops answering, or the I2C bus hangs | servo power off, "Fault" on screen. `pose` and `joint` do the same and say why | 0.5 s, and up to 1.3 s in one rare case ([below](#when-the-i2c-bus-is-in-trouble)) |
| A servo board resets itself (its supply dipped) | the same | 0.2 s |
| Any error inside the control loop | servo power off, "Fault" on screen | the same update |
| The control loop hangs for any other reason | systemd ends the program, then runs `python3 -m crab release`. Started by hand, nothing does: use S2 | 5 s |
| The program is stopped (`systemctl stop`, Ctrl+C, the Pi shutting down) | sits down, then servos off. Pressing Ctrl+C again does not cut this short: use S2 | a few seconds |
| The program or `pose` was started by hand over ssh, and the connection drops | the same as Ctrl+C | at once if the ssh window is closed; about 16 s if the Wi-Fi goes (13 s with a frozen connection), once `setup_pi.sh` has set that up and the Pi has restarted (before that, hours). **S2 is quicker.** A command given as `ssh <pi> '<command>'` has no terminal and is not ended at all: use `ssh -t` |

- **A silent pad is asked whether it is still there.** A pad that is gone keeps its last stick position until Linux notices, so the usual "no messages" rule doesn't catch it. Silence alone proves nothing: a real Xbox pad reports only changes, and one held still said nothing for 38 s. So while a stick is held and the pad is silent, the program asks it for its product number over Bluetooth, about four times a second. Neither news nor an answer for `pad_quiet_s` counts as let go. Measured on the pretend robot: it stood still 1.95 s after the pad's batteries were pulled out (4.0 s with the rule off), and 1.9 s after the last word of a pad carried out of range, which Linux took 7.6 s to notice.
- **A pad that comes back with a stick held waits until it is let go once,** for a quarter of a second: a stick rolled in circles passes through its middle too, for up to 0.12 s when measured. A robot that stopped because its pad was gone must not set off by itself. Before this rule the pretend robot did: on 22 December 2026 the pad came back into range, and the walk went on within about 0.1 s. A button that is already down as the pad connects doesn't count either, except B. The log says when it starts waiting and when the sticks work again. Tried the same evening with the real pad on the pretend robot: it stood still for 59 s while the pad was away and then back with its stick rolling. The owner chose this on 22 December 2026.
- **What it can't tell:** a pad that goes out of range with nothing held isn't asked, so it isn't missed. If it is back before Linux drops it, with a stick pushed, that looks like a normal push and drives at once. A pad paired to a phone doesn't have the rule.
- **A pad that can't be asked is left to Linux to notice** (about 3 s with its batteries out, 7.6 s when it was carried out of range): one that never answers, or a Pi without `python3-dbus`. A pad on a cable needs no asking: pulling it out is noticed at once.
- **A pad paired to a phone can't be asked** by a web page, so there silence still counts as let go. Holding a stick very still probably makes the walk stutter. That is not measured yet (bench step 12).
- **Last resort:** if the program and the I2C bus are both dead, nothing in software can stop the servo boards sending their last pulses. Switch S2 (LOAD) cuts servo power whatever the software is doing.

### When the I2C bus is in trouble

The servo boards and the battery reader share one bus of two lines, clock and data. A chip that doesn't answer makes a message fail at once. A **hung** bus is worse: with its clock line stuck low, each message waits out the bus's time-out, and nothing can interrupt that wait, neither STOP nor Ctrl+C. Linux's own time-out is 1 s. The rule used to count 25 failures, so a hung bus kept servo power on for 14 to 20 s when the program was started by hand, and for up to two minutes in `pose` and `joint`. The owner agreed to this table on 23 December 2026.

Times are from the start of the trouble until servo power is off, and each is the worst case over the moment it starts. They come from the tests, on a stand-in for the bus. **The real bus has not been hung yet** (bench step 1k).

| The bus | Getting up, standing, walking, sitting down | `pose` and `joint` | Resting |
|---|---|---|---|
| Hung: the clock line stuck low | off in 0.5 s | off in 0.5 s | keeps running, says it can't read the cells, refuses to stand |
| The data line stuck low | off in 0.5 s | off in 0.5 s | the same |
| ...and the bus controller trying to free it, which takes 0.3 s a message (rare) | off in 1.3 s | off in 1.3 s | the same |
| A servo board, or both, not answering | off in 0.5 s | off in 0.5 s | refuses to stand |
| A servo board that resets itself | off in 0.2 s | off in 0.2 s | is set up again at the next Stand |
| Only the battery reader not answering | warns, then sits down (the row in the table above) | warns, keeps holding | warns, refuses to stand |
| Slow but working, up to 20 ms a message | carries on, slower | holds | the same |
| Failing now and then, or for less than a quarter of a second | carries on, and everything is sent again | holds | the same |
| Well again after servo power went off | stays off. Stand works again | start it again | the same |

- **How:** the bus gets a time-out of 20 ms. Power goes off after 0.25 s of nothing but failed updates, and at least two of them, counted from the first one. One lost message never drops the robot, not even if the Pi stalls right after it.
- **The time-out belongs to the bus, not to this program.** It holds for every program that uses the bus, until the Pi restarts. Freenove's programs send messages of a few bytes, so 20 ms is plenty for them.
- **One message can hold the loop for about 50 ms** on a hung bus (20 ms, and up to 25 ms while the bus controller is set up again), and for 0.3 s in the rare case. Read in the kernel's source, not measured. Anything else that reads the bus inside the loop adds its own: with a stand-in for the motion sensor on the bus, every time in the table holds except the rare one, which becomes 1.5 s in the tests (1.6 s at most).
- **After the program has ended, servo power comes back by itself** within about 20 s if S2 is on (measured on the board on 23 December 2026): the board switches it on as soon as nothing drives the power pin. As a rule that is harmless, because the boards were told to stop and the servos stay limp.
- **The power lock.** A board that could not be reached still sends its last position, so its servos would pull again with no program running. Then the program leaves the power pin at "off" as it ends, and says so. The same goes for `release`, which systemd runs after the watchdog, and for a program that can't reach the boards as it starts. **To use the servos again: switch S2 off, run `python3 -m crab release` until it says "Servos released.", then switch S2 on.** Until then Freenove's `servo.py` finds servos without power. Not tried on the board yet (bench step 1k).
- **A restart of the Pi undoes the lock,** and servo power is on at once then (measured the same day), while the boards may still send the old position. So: S2 off before you restart the Pi. A Pi that crashes and restarts by itself while the robot stands is not covered: servo power stays on until the program has started again.
- **Not covered:** a message that never comes back at all. The kernel's code has no way for that to happen, short of a fault in the kernel itself. Switch S2 works then.

## Batteries

The cells are **unprotected**, so nothing but this software stops them being run flat. A cell taken below about 3 V is damaged, and can be dangerous to recharge.

- Warn at 6.8 V (3.4 V a cell). Stop at 6.4 V (3.2 V a cell): the robot sits down, cuts servo power and refuses to stand. The kit's own server only beeps, and only below 5.5 to 6 V.
- While the robot rests, a pair that reads next to nothing is taken as missing, not flat: the screen says "servos: no cells" or "Pi: no cells". The limit is 4.0 V for the servo pair and 4.6 V for the Pi's, which reads 4.0 V with no cells in and the Pi on USB power.
- While the robot is up, its servo cells must be there, so a servo pair under 4.0 V is a wrong reading, or its holder came unplugged. It counts as no reading.
- One low reading never sits the robot down by itself, however low. It is averaged with the ones before it, also after a gap in the readings. How far the voltage really dips under load has not been measured yet (bench step 11).
- The Pi's pair is shown and warned about, but never stops the walk: the Pi can't switch itself off.
- If the cells can't be read at all, nothing would notice them running flat. So the robot warns, then sits down, and stands again only once a reading is back. One missed reading is no alarm: the last one counts for about 2 s.
- **The readings are only as good as the board's 5 V, and they err the wrong way.** The reader measures the cells against that supply. On 23 December 2026 it sagged to 4.43 V with the Pi on S1, and both pairs read 9.1 V, more than two full cells can have. At that supply the 6.4 V stop would come only at about 5.7 V (2.8 V a cell). Nothing corrects for this yet.
- **The reader sits ahead of switch S2,** so the program can't see whether S2 is on (measured the same day). With S2 off it stands, walks and holds as if the servos had power, and says nothing. When S2 comes back on, every servo jumps at once to where the program has them by then. **So press STOP, B or Ctrl+C before S2 goes back on:** that ends the signals, and the servos stay limp. The app's help, `pose` and `joint` say so. Only a sensor behind the switch could tell the program.
- All thresholds and times are in `[battery]` in the robot file. `enforce = false` shows the readings, and warns when there are none, but never refuses to move.
- Charge the cells in a proper 18650 charger: the robot's USB port doesn't charge them. Don't leave cells in a robot you aren't using: the Pi's pair drains with S1 on.

## Why a web page instead of an app-store app

- **One app for iPhone and Android**, with nothing to install, sign or keep updated: the robot serves the page, so the app always matches the robot's software.
- **Open source, and small enough to read:** [code/web/](code/web/) is about 1,100 lines of plain JavaScript, HTML and CSS with no build step and no outside packages, under the Apache-2.0 licence ([LICENSE](LICENSE)).
- **The browser already reads an Xbox pad** paired to the phone (the Gamepad API), on both systems.
- **"Add to Home Screen"** gives it an icon. On iPhone it then opens full screen. On Android over plain http, it is a plain shortcut that opens in the browser: Brave on a Galaxy says "This app cannot be installed" and offers "Create shortcut".

What this costs:
- The page must stay open and on screen while you drive. The screen can dim and lock, because browsers allow "keep the screen awake" only over https. Set the phone's auto-lock longer, or see https below.
- No vibration on iPhone.
- Video is MJPEG: simple and low-delay on a home network, but heavy on data (an estimated 3–6 Mbit/s at 640×480, 20 frames a second).

**Who can drive it.** Anyone on the same Wi-Fi who opens the page and knows the PIN. Setup gives each robot its own PIN ([software.md](software.md)), and a phone that gave it once is remembered. Over plain http the PIN keeps other people's browsers out but is not a lock: someone listening on the Wi-Fi could read it. `--cert`/`--key` serve https instead, which the VR headset will need anyway ([roadmap.md](roadmap.md)). A pad paired to the Pi needs no PIN: whoever holds it drives.

## Built with the later features in mind

- **One file describes the robot**, and the walking code, the app's leg drawing and the tests all read it.
- **The walk knows nothing about servos**, so a learned policy can later replace or correct it.
- **The body is behind a small interface** ([code/crab/hardware/](code/crab/hardware/)) with a `read_feedback()` for what the robot feels. Today that is tilt and distance (pretend ones so far). Servos that report position and current slot in there too.
- **Every input speaks the same intent message.** A Steam controller or a VR page is one more sender. The intent already carries an absolute head angle (`pan_to`, `tilt_to`) for a headset.
- **50 updates a second**, the same rate MicroDuck's walking policies run at.
