# First bench test

Commands are in [software.md](software.md). Nothing here has run on the real robot yet, so go in order: the early steps move nothing, the middle ones move one thing at a time with the feet in the air, and only the last ones walk. Write the numbers down in the table at the end.

Keep a hand near switch **S2 (LOAD)**: it cuts servo power whatever the software is doing.

## Before the robot: on any computer

- [ ] **1. The app with no robot:**
  - Run `python -m crab --sim` and open the page on the computer, then on your phone.
  - Pair the Xbox pad with the phone and press a button.
  - Pass: Stand up works; both touch sticks and both pad sticks move the drawn legs and the test card; LT/RT turn; B and STOP drop it to "resting".

## On the Pi: robot on a box, feet in the air, program stopped

The kit is built, tested and calibrated with Freenove's tutorial. `setup_pi.sh` has run. Stop the program for steps 2–8: `sudo systemctl stop crab-robot`.

- [ ] **2. What is connected:**
  - `python3 -m crab check`. It moves nothing.
  - Pass: both servo boards and the battery reader "found"; I2C speed 400 kHz; the camera named; the pad listed if it is paired and on.
- [ ] **3. Which battery reading is which:**
  - `check` shows both pairs, each 7 to 8.4 V on charged cells.
  - Switch S2 (LOAD) off and run it again. Pass: "servo cells" now reads under 4 V, "Pi cells" is unchanged.
  - If neither changed, the board measures the cells ahead of the switch: take the servo pair's two cells out instead.
  - If the wrong one dropped, swap `servo_adc_channel` and `pi_adc_channel` under `[battery]` in `local.toml`.
  - With a multimeter: if a reading is off by more than 0.2 V, scale `adc_volts_per_count` under `[hardware]`.
- [ ] **4. Assembly pose:**
  - `python3 -m crab pose assembly`
  - Pass: every leg straight out and level with the knee bent slightly down, head straight ahead: the pose the legs were fitted in. Ctrl+C lets every servo go limp.
  - A leg that points elsewhere: its horn is on a different notch than Freenove's `servo.py` pose, or a servo is on the wrong channel.
- [ ] **5. Calibration:**
  - `python3 -m crab import-calibration <Freenove's folder>/Code/Server/point.txt`
  - Stand the robot on the kit's printed calibration sheet, then `python3 -m crab pose calibration`.
  - Pass: every foot tip sits on its mark, as it did in Freenove's client.
- [ ] **6. Rest height:**
  - Lay the robot on the floor on its belly, servos limp. Measure from the floor up to the axis of a leg's lift servo (the second servo out from the body).
  - Put the number in `local.toml` as `rest_height_mm` under `[stance]`. The robot file's 20 mm is a guess.
- [ ] **7. Head directions:**
  - `python3 -m crab joint head.pan 30`. Pass: the head looks to the robot's own left.
  - `python3 -m crab joint head.tilt 30`. Pass: it looks up.
  - Wrong way: set `sign = -1` under `[head.pan]` or `[head.tilt]` in `local.toml`.
  - Then try the ends: `head.pan 90`, `head.pan -90`, `head.tilt 90`, `head.tilt -40`. A servo that strains or buzzes against a stop needs a smaller `limits` entry.
- [ ] **8. Leg directions**, on one right leg and one left leg:
  - `joint RF.coxa 20`: the foot swings towards the front. `joint LF.coxa 20`: towards the back. (Both are anticlockwise seen from above.)
  - `joint RF.femur 20` and `joint LF.femur 20`: the leg lifts.
  - `joint RF.tibia 60` and `joint LF.tibia 60`: the shin folds down, 60° from straight.
  - These follow from the kit's own formulas, so a failure here means this robot differs from the kit as documented.
- [ ] **9. Letting go:**
  - `python3 -m crab pose stand`, then Ctrl+C. Pass: every servo limp at once.
  - `sudo systemctl start crab-robot`, stand it up from the app, then `sudo systemctl stop crab-robot`. Pass: the legs lower, then go limp.
  - Stand it up again, then `sudo systemctl kill -s KILL crab-robot`. Pass: limp within about a second, and the app is back within ten.
  - After each, push a leg gently. Note whether it is fully free or still powered (open question 7).
- [ ] **10. First stand, feet still in the air:**
  - Program running, app open. Press Stand up.
  - Pass: the legs wake one after another, opposite corners first, then all push down to the standing pose together.
  - Push the walk stick a little: the legs step in the air. Try all three gaits at speed 1, sideways, and turning.
  - STOP: everything limp.

## On the floor

Clear two metres of floor. Start at speed 1.

- [ ] **11. Walk:**
  - Tripod gait, speed 1: forward, back, sideways, turn on the spot, then a curve (stick and trigger together).
  - Then speeds 2 and 3. Time one metre at each. The settings work out to 11.5, 15.9 and 20.5 cm/s: about 9, 6 and 5 seconds a metre.
  - Watch for:
    - **Feet scuffing or stubbing as they land** → set `dwell = 0.1` under `[gait]`.
    - **Legs not keeping up at speed 3** (short, hurried steps, the body sagging, a much lower speed than calculated) → the servos are too slow for it: lengthen the last `swing_s` entry.
    - **A banner "A leg is at the end of its reach"** → note what you were doing.
  - Note the lowest "servos" voltage shown while walking on fresh cells. A low-cells warning on fresh cells means the reading or the thresholds are off.
- [ ] **12. Pad out of range** (the pad-quiet rule), with the pad paired to the Pi:
  - Hold the left stick fully forward, as still as you can, for 30 s. Pass: the walk never hesitates, and the log has no "nothing from the pad" line.
  - While walking with the stick held, switch the pad off (hold the Xbox button about 6 s) or pull its batteries. Pass: the robot stops within 2 s. Note the time.
  - Repeat both with the pad paired to the phone and the page open.
  - Hesitations → raise `pad_quiet_s` under `[safety]`. Never stops → tell the session: the rule's guess is wrong for this pad.
- [ ] **13. Losing the driver:**
  - Walk with a touch stick held, then lock the phone. Pass: stops at once.
  - Walk again from a laptop's browser with W held, then switch the laptop's Wi-Fi off with the mouse. Pass: stops within about half a second.
  - Leave it standing, untouched. Pass: it sits down after 2 minutes.
- [ ] **14. Both phones** (iPhone and Android):
  - The page opens at `http://<the Pi's name>.local`, the video shows, and the first chip reads "connected" with a delay under about 50 ms.
  - Switch to another app for a minute and come back. Pass: "connected" again within a few seconds, without touching anything.
  - Add it to the Home Screen and open it from there.
- [ ] **15. Cells:**
  - Walk until the low-cells warning (6.8 V) and note the minutes. Stop there and charge.
  - To see the stop rule without draining cells: under `[battery]` in `local.toml`, set `stop_v` to 0.2 V above the "servos" reading on screen, then `sudo systemctl restart crab-robot`. Pass: the screen says the cells are flat, it refuses to stand, and the buzzer sounds every 2 seconds. Remove the line afterwards and restart again.
- [ ] **16. Heat, after 10 minutes of walking:**
  - Touch the lift and knee servos: warm is fine, too hot to hold means shorter runs or a lower stance.
  - `vcgencmd measure_temp`: well under 80 °C, where a Pi 5 starts to slow itself down.

## Numbers to bring back

| Step | What | Value |
|---|---|---|
| 3 | Battery channels as in the robot file, or swapped? | |
| 6 | Rest height (mm) | |
| 7 | Head pan and tilt: sign as guessed, or flipped? | |
| 9 | Legs free or still powered after the program exits? | |
| 11 | Seconds per metre at speeds 1, 2, 3 | |
| 11 | Scuffing? Legs keep up at speed 3? | |
| 11 | Lowest servo voltage while walking | |
| 12 | Seconds to stop after the pad is switched off (on the Pi / on the phone) | |
| 12 | Any hesitation in 30 s of steady stick? | |
| 14 | Delay shown on each phone (ms); reconnect after switching apps? | |
| 15 | Minutes of walking to the low-cells warning | |
