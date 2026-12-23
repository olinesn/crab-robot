# A calibration step of the robot's own

A design, written on 23 December 2026, changed the same day after a deep review, and approved in its three choices by the owner that day ("The owner's choices"). **Nothing here is built, and nothing here has run on the robot:** it has no legs yet, and on 23 December 2026 the first loose servo to get power did not move (cause open, bench step 1i). Calibration is the one step that still needs Freenove's code ([roadmap.md](roadmap.md), "All necessary code open source and shareable"). This file says how the program does it by itself, how that is proved on the built robot, and how the build is split.

## The design in a few lines

- **One new bench command, `python3 -m crab calibrate`,** run from a terminal on the Pi, like `pose` and `joint`.
- **The robot lies on its belly on the calibration sheet.** The command holds every foot level with its hip, above its mark. The owner picks a leg and moves its foot 1 mm at a time with the arrow keys until the tip touches the middle of the mark, marks it as right, and saves.
- **The marks are where the robot file says the feet rest:** 140 mm out from each hip. The kit's printed sheet has them there to within 0.5 mm, so it serves as it is.
- **It stands in for Freenove's tool exactly.** The numbers on screen mean what the numbers in their window mean, and the result is the file the program already reads, `calibration.json`. The file it replaces is kept, and one command puts it back.
- **The first build changes nothing about how the robot stands or walks.** Freenove's calibration counts heights from the sheet, not from the hips (finding 1 below), and so does this one, for now. Counting from the hips is a later change that needs no new calibration.
- **No new library.** Nothing changes in the app, the state message, `code/crab/hardware/`, the 50 times a second loop or the robot program's stop rules.
- **Proved on the robot in the week of 28 December:** with a ruler, and against Freenove's own calibration made first in the same sitting, foot by foot ("The check on the built robot").

## What Freenove's calibration does

Read on 23 December 2026 from Freenove's code (`Code/Server/control.py`, `Code/Client/Main.py`, at their commit b7d228c of 7 March 2026), their paper `Calibration_Graph.pdf` and section 4.2.4 of their tutorial with its three pictures. Their code is CC BY-NC-SA 3.0: facts were read from it, nothing is copied, and nothing of theirs was run.

- **The steps:** lay the paper on a level table, put the robot on its printed outline, connect the client, press "Calibration", nudge each of the six legs until its foot is on its mark, press "Save".
- **The legs start level with the hips:** every foot is told (140, 0, 0), with all 18 servos powered at once.
- **One press moves a foot 1 mm** along x, y or z of that leg: x out from the hip, y anticlockwise seen from above, z up. The paper prints these three arrows at every mark. There is no limit on the values.
- **`point.txt` holds six lines,** legs 1 to 6 (RF, RM, RR, LR, LM, LF), each the x, y, z the foot was told when it sat on its mark. As shipped every line is 140, 0, 0.
- **The correction** of each joint is the joint angle for that point minus the joint angle for (140, 0, 0). `import-calibration` reads the file the same way: leg order, signs and formula agree with theirs to a millionth of a degree when their rounding is left out.
- **The paper** is a drawing at 1:1 for A2 paper, with a 100 mm bar to check the print. It shows the body's outline and six dots of 6 mm. Each dot is 140.0 mm from its hip. The dots are within 0.5 mm of where our robot file puts the feet (their corner hips are drawn at 93.8 mm and 35.9°; ours are 94 mm and 36°).
- **The body rests low over the paper and the feet touch it,** judged from their photo. Nothing fixes the body or the height of the feet: both are by eye.
- **The tutorial gives no tolerance** and doesn't say what to do with a leg that is far off. Its picture of the window shows corrections of up to 45 mm, which work out to 12 to 27° at the knee on the four legs worked out. Whether that was a finished calibration is not known.
- **Their server needs what their installer puts on the Pi.** `Code/setup.py` rewrites `/boot/firmware/config.txt`, switches SPI on and switches the camera's automatic detection off ([bench-test.md](bench-test.md), step 1c). Their client opened its window on the owner's computer on 23 December 2026 (step 1g); it has not connected to anything yet.
- **The head takes no part.**
- **The servo in their photo is marked MG996R.** That type has 25 teeth on its shaft, so a horn can be moved in steps of 14.4°. Check the mark on this kit's servos.

### Two findings that reach beyond this design

**1. Freenove's calibration counts heights from the sheet, and this program's files mix that with heights from the hips.**
- Without a correction, z = 0 means "foot level with the hip's lift axis". But the reader lowers each foot until it touches the paper, with the body lying on it. If the lift axis is h mm above the paper, a perfectly built robot ends at (140, 0, −h), not at (140, 0, 0).
- Their code takes that as a fault of the joints. From then on "z = 0" is the surface the body lies on, and their standing height of 39 to 44 mm is how far the belly is raised.
- **There are two readings that each fit together, and bench step 6 as it stood until 23 December 2026 was neither:**

| | Heights from the sheet (Freenove's) | Heights from the hips (real) | The old bench step 6: their file imported, and `rest_height_mm` as measured |
|---|---|---|---|
| z = 0 is | the surface the body lies on | the hip's lift axis | the surface |
| `rest_height_mm` must be | 0 | h | set to h: **counted twice** |
| As the legs wake | the feet touch the floor | the feet touch the floor | **the feet are told h below the floor,** and push the body up by 20 to 27 mm at once |
| `height_mm = 45` stands the robot with | its belly 45 mm clear, hips 45 + h up: the kit's own stance | its hips 45 mm up, belly 18 to 25 mm clear: **lower than the kit stands.** To keep the kit's stance the standing numbers must be raised by h | belly 45 mm clear |
| The leg maths | every leg is tilted by a false angle at its lift joint | true | tilted |

- **What the tilt does** (worked out with this program's own leg maths, for h = 25 mm): the false angle is about 14.5° at the lift joint and 2° at the knee. Standing, the feet are really 129 mm out, not 140. A foot told to travel 70 mm level along the floor really travels about 65 mm when it moves sideways to its leg. When it moves along its leg it travels about 68 mm and sinks or rises by about 15 mm on the way. Freenove's own walk has the same tilt, and their robot walks: how much it costs this walk is not known.
- **How sure:** the maths is certain. That h is well above 0 is a reading of their pictures: the window in the tutorial shows z from −22 to −37 mm on all six legs. Bench step 6 measures h (the robot file guesses 20 mm).
- **This design's answer, chosen by the owner on 23 December 2026:** the first build stays on Freenove's reading, so that the first stand and the first walk are the ones their program is known to do. With a calibration made on the sheet, by either tool, `rest_height_mm` is 0. Counting from the hips comes after the first walk, as its own small change ("Left for later").

**2. Their rounding can leave an imported calibration a few millimetres off.**
- Their server rounds every joint angle to a whole degree, and two in-between values to two decimals. This program doesn't round.
- For the same `point.txt` the two can differ by up to 0.5° at the hip's turn joint, 1.4° at the lift joint and 1.1° at the knee: up to about 3 mm at a foot. The comment in `model.py` says half a degree; that holds for the turn joint only.
- So bench step 5 can show feet up to about 3 mm beside their marks with nothing wrong in either program. A calibration made with this program's own maths doesn't have that gap: what the owner sees is what is saved.

## The procedure

**In front of the owner:** a level table, the sheet, the robot, a laptop with a terminal logged in to the Pi, a strip of ordinary paper, a ruler, sticky tape and a pencil. It should take 10 to 15 minutes.

**Before:**
- Bench steps 2 to 4 have passed: the chips answer, the cells read right, and the assembly pose shows that every horn is on the right notch.
- **The hips' height is measured first** (bench step 6, which needs no power): lay the robot on its belly and measure from the table up to the lift axis of the two middle legs and one front leg. The three should agree within 1 mm. Their average goes to the command as `--hips`.
- The robot program is stopped. From bench step 9 on, stopping it waits for the owner's "go".

**The steps:**
1. Tape the sheet to the table. Lay the robot on it, belly down, lined up on the outline, legs spread. Draw round the body with the pencil, so that a shift shows.
2. **Switch S2 is off. Run `python3 -m crab release`,** so that no old signal is left in the servo boards. The owner says "go" in chat. **Then S2 goes on,** with a hand staying near it, and only then, in the terminal on the Pi: `python3 -m crab calibrate --hips 27` (their own number).
3. The command reads the cells as `pose` does, says what is about to move, and waits for Enter. Then the servos get power one after another, and every foot goes level with its hip, as in Freenove's tool: on a well-built robot that is 20 to 27 mm above the sheet.
4. **For each leg:** press its number, 1 to 6. Its foot hops up 10 mm and back, so that it is clear which one moves.
   - `d` lowers the foot 1 mm, `u` raises it; Page Down and Page Up move 5 mm. Lower it until the strip of paper under the tip is just caught: it drags but pulls out.
   - The arrow keys move it on the sheet: ↑ and ↓ along the sheet's X arrow (out and in), ← and → along its Y arrow and against it.
   - Raise it 1 mm before a sideways move, so that it doesn't drag the sheet.
   - `t` lifts the foot 10 mm and sets it down again. **A foot is right when** it comes down with its tip on the middle of the mark, seen from straight above, and catches the strip.
   - **Space marks the foot as right.** Moving it again takes the mark away.
5. `s` saves the legs that are marked right, after showing them and asking `y`. A leg without the mark keeps what it had before. The command keeps holding, so the feet can be looked at once more. `q` lets go.
6. **Look again from the file:** `python3 -m crab pose calibration`. Every foot sits on its mark and catches the strip.
7. Start the robot program again: it reads the file when it starts.

**The screen** shows what each foot is told, in the same three numbers Freenove's window shows:

```
Calibration: Freenove Big Hexapod (FNK0052). Hips 27 mm above the sheet. Servo cells 7.9 V (ok).

      leg   out  left    up       turn   lift   knee   (degrees)
  1 ✓ RF    143     4   -25       +1.6  -15.5   -4.1
> 2   RM    138    -3   -27       -1.2  -15.1   -1.0
  3   RR    140     0     0        0.0    0.0    0.0   not placed
  ...
1-6 leg   arrows 1 mm on the sheet   u d up, down (Page Up, Page Down: 5 mm)   t tap   space: this foot is right
0 this leg back to where it began   s save   q let go and leave   Ctrl+C lets go at once
```

- **A perfectly built robot ends at 140, 0, −27** (minus its own hip height) on every leg. The −15° at every lift joint is the hips' height, as in finding 1.
- **How small a nudge is:** 1 mm. One count of the servo board is 4.88 µs, which is 0.44° of a servo, or about 1 mm at a foot 140 mm out. A smaller nudge would often move nothing.
- **It starts from the calibration the robot already has,** with every foot 10 mm higher, so a second go only refines. `calibrate --fresh` starts from none.
- **`s` can be pressed after each leg.** What is saved is then safe if the connection drops.
- **`calibrate --sim`** runs the same screen on the pretend robot, to learn the keys. It writes nothing.

**Why a terminal and a keyboard, not the pad or the app:**
- It is one more bench command beside `pose` and `joint`, and it lets go the way they do: Ctrl+C, a closed window, a lost connection.
- The app would need a new mode in the 50 times a second loop, new messages, and every stop rule of the robot program thought through again for a robot that is powered but not standing. That is the most code for the least gain.
- The pad would let the owner look at the foot instead of the screen. It can be added to the same command later, if the keyboard turns out clumsy at the bench, or if a laptop can't sit beside the sheet. It is not in the first build.

## The target

- **A mark is at `foot_radius_mm` (140) out from its hip, along the way the leg points,** on the surface the body lies on. Every number comes from the robot file, so a bigger body gets its marks from its own file.
- **The kit's printed sheet is used as it is.** Its marks agree with the robot file within 0.5 mm. That is a measurement of a part of the kit, like a leg's length. The sheet itself is Freenove's drawing: it is not copied into this repository or traced.
- **No part is needed,** so the laser cutter and the acrylic stay free. A sheet is enough because the feet touch it: there is nothing to sight across.
- **Lining the body up exactly matters little.** A body 3 mm off its outline shifts all six marks the same way, which only moves where the program thinks the body's middle is. The feet are still right against each other, which is what the walk needs. The cost at the feet is well under a millimetre.
- **A sheet drawn by the program,** `python3 -m crab calibration-sheet`, is designed below as part B and proposed for later: this kit has its sheet, and the table here is enough to check any sheet with a ruler or to draw one by hand.

**Distances between the marks, from the robot file:**

| Between | mm |
|---|---|
| RM and LM | 450.0 |
| RF and LF, RR and LR | 275.1 |
| RF and RR, LF and LR | 378.6 |
| RF and RM, RM and RR, LF and LM, LM and LR | 208.5 |
| RF and LR, LF and RR | 468.0 |

## The result

- **`calibration.json`, on the Pi beside the program,** as today. `deploy.sh` never touches it.
  ```json
  {
    "source": "python3 -m crab calibrate",
    "made": "2026-12-29T14:12",
    "robot": "Freenove Big Hexapod (FNK0052), as built from the kit",
    "heights_from": "sheet",
    "hips_above_sheet_mm": 27,
    "placed": ["RF", "RM", "RR", "LR", "LM", "LF"],
    "feet_mm": {"RF": [143, 4, -25], "RM": [138, -3, -27]},
    "offsets_deg": {"RF.coxa": 1.6, "RF.femur": -15.5, "RF.tibia": -4.1}
  }
  ```
  - The program reads only `offsets_deg`, as now, so files written before this still load.
  - `feet_mm` is what each foot was told when it sat on its mark: the same three numbers as a line of Freenove's `point.txt`.
  - `heights_from` and `hips_above_sheet_mm` are kept for the later change to heights from the hips, which works the offsets out again from `feet_mm` without powering anything. The hip height lives in this file and nowhere else, so two copies can't drift apart.
- **An offset is** the joint angle for the point the foot was told minus the joint angle for (140, 0, 0): the formula `import-calibration` already uses.
- **Undoing a bad one:**
  - Every write first copies the file it replaces to `calibration.previous.json`, and replaces the file in one move, so an interrupted write leaves the old one whole.
  - `python3 -m crab calibrate undo` swaps the two, so a second undo brings the new one back.
  - `python3 -m crab calibrate show` prints both, and the difference foot by foot. It also prints where the foot tips really are in `pose stand`, counting the hips' height, for the ruler ("The check on the built robot"). Neither command powers anything.
  - With no file at all the robot runs uncalibrated, as it does today.
- **A leg that was never marked right is never saved.** On a fresh start it stays uncalibrated, and `show` and the screen say which legs those are.
- **`import-calibration point.txt` stays as it is,** for someone who used Freenove's tool, and gets the same undo. `pose calibration` stays as it is too.
- **`rest_height_mm` is 0 with a calibration made on the sheet,** by either tool (finding 1). [bench-test.md](bench-test.md) step 6 says how to tell, from the average of the six third numbers of `point.txt`: 0 when it is nearer to minus the measured hip height, and the measured height when it is nearer to 0. A file that still reads 140, 0, 0 on every line was never saved. Before 23 December 2026 the step said to put the measured height there, which counts it twice.

## Safety

**Everything under the "go" rule applies.** `calibrate` powers all 18 leg servos and the head's two, so it joins `pose` and `joint` in that rule: the owner's "go" in chat, a hand near S2, and from bench step 9 on a "go" for stopping the robot program first.

**What limits a nudge:**
- One key is one step of 1 mm (5 mm for Page Up and Page Down), which turns a joint by about 1° at most (5°).
- At most ten steps a second. Keys that arrive faster are thrown away, not saved up, so a held key stops when it is let go and a pasted text can't run on.
- **No foot may be told more than 20 mm below where a well-built foot touches the sheet** (`max_press_mm`; the touching height is minus `--hips`). A foot told below the sheet lifts its corner of the body, and letting go then drops it. This bounds that drop at under 20 mm, less than the 45 mm the robot's STOP already drops it from. A foot that still hangs in the air at that limit has its lift horn a notch off: move the horn.
- No joint's offset may pass 35° (`max_offset_deg` in a new `[calibration]` table of the robot file). The number is wide on purpose: the window in Freenove's tutorial works out to as much as 27° at a knee, so a tighter limit could refuse a real kit. It is set again from this robot's own values after the leg week.
- A joint is marked on screen when its offset is more than 8° away from the same joint's middle value on the six legs. Its horn is then probably one notch off (a notch is 14.4°), and moving it is the cleaner cure. Offsets that all six share are the kit's shape and the hips' height, and are right.
- A step that would pass one of these limits, a joint's limit or a servo's 0 to 180° is refused, with a short beep.

**How the owner stops it:** `q`, Ctrl+C once, closing the terminal, and switch S2, which works whatever the software does.

**The program can't see switch S2.** On this board the cells' reader sits ahead of the switch: with S2 off it still read 7.9 V (measured by the bench sitting on 23 December 2026). So with S2 off the command goes ahead as if the servos had power, and takes nudges. When S2 then comes on, all 18 leg servos jump at once to where they were told, under the owner's hands. The rules, the same as for `pose` and `joint`:
- **S2 is on before the command is told to move,** which is before Enter. The line that asks for Enter says so.
- **S2 never goes on while the command holds.**
- **After S2 was switched off in an emergency:** end the command, run `python3 -m crab release`, and only then switch S2 on again.

**"Lets go" means, every time:** the servo supply is switched off and every channel of both servo boards is set to send no signal. It does not count on the supply staying off once the command has ended: on this board the supply comes back by itself within about 20 s after a program has ended, if S2 is on (measured on 23 December 2026). With no signal a servo is limp whether or not it has power. If a board can't be told to stop, the supply is locked off and stays off after the command has ended, and the command says how to go on ([design.md](design.md), "When the I2C bus is in trouble"). `calibration.json` is untouched unless `s` was confirmed.

**Every input against every phase:**

| What comes in | Asking (no power yet) | Going to the pose (about 1 s) | Holding and nudging | Saving |
|---|---|---|---|---|
| No key | waits; no power | — | warns after 4 minutes, lets go after 5 (`idle_s`) | waits for `y`, under the same 5 minutes |
| A nudge key | ignored | ignored | one step, if inside the limits | counts as "no": back to nudging |
| A key held down, or pasted text | ignored | ignored | ten steps a second at most, the rest thrown away; ends at a limit | counts as "no" |
| A byte that is no key of ours | ignored | ignored | ignored | counts as "no" |
| Ctrl+C, `kill`, systemd | ends | lets go at once | lets go at once | the file is whole: either the old one or the new one. Then lets go |
| The terminal goes (window closed, ssh lost) | ends | lets go, as `pose`: at once for a closed window, about 16 s for lost Wi-Fi | the same | the same |
| Started without a terminal (`ssh pi '…'`), or without `--hips` | refuses to start | — | — | — |
| Cells can't be read | not moving, as `pose` | — | one missed reading: nothing. 2 s: says so. 10 s (`unread_sit_s`): **lets go** | the same |
| Cells read about 0 (their holder unplugged, or no cells in) | not moving, as `pose` | counts as no reading | counts as no reading | the same |
| Switch S2 is off | **not noticed:** the command asks for Enter and goes on as if the servos had power | not noticed | not noticed: nudges are taken and nothing moves. Switching S2 on now makes every servo jump at once. **End the command first** | not noticed |
| One low reading (a dip) | averaged, as `pose` | averaged | averaged over 3 s: nothing | nothing |
| The first reading after a gap | — | — | joins the average where it left off, as in the robot program | the same |
| Cells low | says so, goes on | — | says so once, goes on | goes on |
| Cells flat (averaged) | not moving, as `pose` | — | **lets go**; won't start again until they are charged | saves first, then lets go |
| A reading stuck on one value | can't be told from steady cells. Nothing notices, as in the robot program. The 5 minutes without a key bound it | | | |
| One servo message fails | — | the next one tries again | the next one tries again | the same |
| Servo messages keep failing, or the I2C bus hangs, or a board resets itself | — | by the board driver's own rule, as for `pose` ([design.md](design.md), "When the I2C bus is in trouble"), not a figure of this command's: once servo messages have failed for 0.25 s without a break, or a board has reset itself, the driver gives an error and the command lets go. Servo power is off within 0.5 s of the fault, and within 1.3 s in one rare case, because the command sends its angles at least ten times a second, also when nothing changes. The rule has been on `main` since 23 December 2026 and has run against a stand-in only: bench step 1k tries it on the real bus. **S2 is quicker** | the same | the same |

**The one place this differs from `pose`:** with flat cells, or no reading for 10 s, `pose` keeps holding, because letting go could drop a robot that stands. `calibrate` lets go, because the robot lies on its belly and the most that can drop is a corner, by under 20 mm. It is a new rule for a new command; no rule of the robot program or of `pose` changes. The coordinator read this table as it stood at about 7:50 AM on 23 December 2026, and had no objection to it or to this rule. Three rows changed after that, and the steward was told for the coordinator: the row for a hung or failing servo board (the coordinator's own point), the row "cells read about 0", and the new row "switch S2 is off", which the program does not notice.

## What depends on this kit's shape

| What | Why | With a later body |
|---|---|---|
| One point per foot settles the whole leg | a foot's place has three numbers and the leg has three joints | a leg with more joints needs a second target for each extra joint, such as "last part upright" against a set square, and nudging joint by joint. The file doesn't change: it already holds one offset per named joint |
| The body lies flat with all hips at one height | the kit's bottom plate is flat | a body that can't lie flat needs blocks of a known height |
| Nudging by eye | hobby servos don't say where they are | servos that report their angle ([roadmap.md](roadmap.md)) turn this round: the owner puts each limp foot on its mark by hand and the program reads the joints. The sheet and the file stay |
| Marks 140 mm out from each hip | `foot_radius_mm` and the hips in the robot file | read from that robot's file |
| Six legs on keys 1 to 6 | the robot file lists six | as many keys as the file has legs |
| The sheet fits A2 | this body's size | printed in tiles, or cut on a board |

**What one point per foot can't catch:**
- A servo that turns a little more or less than 180° for the full range of pulses. The calibration is then right at the marks and drifts away from them.
- A leg part that is longer or shorter than the robot file says. It goes into the offsets as a false angle.
- Check 2 below is there to show either. If it fails while check 1 passes, the cure is a second point per leg, or the joint-by-joint way against a set square that legs with more joints will need anyway.

## The check on the built robot (week of 28 December)
One sitting, with the legs on. The owner chose on 23 December 2026 to run Freenove's own calibration first and this one after it, compared foot by foot. Every step that powers a servo waits for the owner's "go". The owner writes the numbers into the bench table.

**The order, so that a fault can be told apart from new code:**
1. **Hip height** (bench step 6): three legs measured, with no power.
2. **Bench steps 2 to 4 on the code that is on `main`.** They are the first power to the legs and the first real test of the hand-copied servo maths. Nothing from the calibration branch is on the Pi yet.
3. **Freenove's calibration,** as bench step 5 has it today. Tape the sheet down, lay the robot on it and draw round the body with a pencil first. Their server needs their installer: before it runs, do what bench step 1c says (keep a copy of `/boot/firmware/config.txt`, note the camera port). Nudge, Save, and copy their `point.txt` away. **Don't move the robot or the sheet from here on.**
4. Stop their server, then `python3 -m crab release`: their server leaves the legs powered. Then `python3 -m crab import-calibration point.txt` and `pose calibration`. For each foot, write down how far its tip is from the middle of its mark, in mm. This is bench step 5, still on `main`'s code.
5. With the program off and the servos released, copy the calibration branch to the Pi. The robot stays on the sheet.
6. `python3 -m crab calibrate --fresh --hips <height>`: all six legs, each tapped and marked right, then `s`. Note the minutes it took, and any key that did nothing or did too much.
7. **How well a foot can be placed at all:** write down the three numbers of two legs. Press `0` on each, place it again, and write the numbers down again. The largest difference is this robot's own spread, called R below.
8. `q`. Check that the body is still inside its pencil line. Then `pose calibration`, now from the new file: the same six distances as in step 4.
9. `python3 -m crab calibrate show`: the six points of both calibrations and their differences.
10. **Far from the marks:** robot on a box, feet in the air. `pose stand`, and once more with `height_mm = 100` under `[stance]` in `local.toml`. With a ruler, each time: tip to tip for RM–LM, RF–LF and RF–RR, and how far each tip hangs below its hip's lift axis. `calibrate show` prints what they should be for this robot's hip height.

**What passes, and what a miss means:**

| Check | Passes when | If not |
|---|---|---|
| **1. The feet come back** (step 8) | every tip is within R + 1 mm of the middle of its mark, and none is farther from its mark than it was after the import (step 4), plus 1 mm | **look closer, it is not yet a fault:** the legs went limp and came back from another side. Run `pose calibration` once more. A foot that misses the same way both times, by more than twice R: tell the session. That the file holds exactly what the command held is proved without a robot, by a test |
| **2. The leg maths holds far from the marks** (step 10) | every distance is within 5 mm of what `show` prints, and every depth within 4 mm, at both heights | off by the same amount at both heights: the hip height was measured wrong (5 mm there shows as 5 mm here). Off mostly at 100: the servos don't turn 180° for the full range of pulses (5 % too far shows as 4 to 8 mm there, 10 % as 8 to 16 mm). Tell the session the numbers. A leg part 5 mm longer than the robot file says shows as 3 mm at most, so this check does not catch it |
| **3. It agrees with Freenove's** (step 9) | for every leg, no number of the two points differs by more than R + 3 mm. The 3 mm is their rounding | steps 4 and 8 say which of the two put that foot nearer its mark. If Freenove's is nearer, this step has a fault. If ours is nearer on that leg and fine on the others, their nudging of that leg was off |
| **4. Finding 1** (steps 3 and 10) | the six z values in their `point.txt` lie near minus the hip height, and standing at 45 the middle feet are about 428 to 433 mm apart, not 450 | if the average of the z values is nearer to 0 and the feet are 450 mm apart, the hips' height is not inside the offsets, finding 1 is wrong for this robot, and `rest_height_mm` is the measured height after all. Six lines of 140, 0, 0 mean something else: the file was never saved |

**What `show` should print, for three hip heights** (heights from the sheet, as in the first build):

| Hip height | `pose stand` at 45: tips below their lift axes; RM–LM; RF–LF; RF–RR | At 100 |
|---|---|---|
| 20 mm | 65 mm; 433; 265; 365 | 119 mm; 411; 252; 347 |
| 25 mm | 70 mm; 428; 262; 361 | 124 mm; 401; 246; 339 |
| 30 mm | 75 mm; 424; 260; 357 | 128 mm; 391; 240; 331 |

- **The step is proved** when checks 1, 2 and 3 pass. From then on calibrating this kit needs nothing from Freenove.
- **Check 1 alone is not proof:** both ends of it are this program. Check 2 brings in a ruler at poses the calibration never saw, and check 3 a second program.

**To measure with one loose servo, as soon as one moves** (the sitting's step 1i; it uses `joint`, so nothing new is needed, and takes about five minutes). **It can't be done yet:** on 23 December 2026 neither head servo moved, with this program or with Freenove's, and the cause is open. The build doesn't wait for it: the limits above come from R, which is measured in the leg week. What it settles is whether 1 mm is the right size for a nudge, and whether a second point per leg is needed:
- Fix a straw or skewer of about 150 mm to the servo's arm, with a ruler behind its tip.
- `joint head.pan 0`, then `0.5`, `1`, `1.5`, `2`, and back down the same way. Does the tip move at every half degree (about 1.3 mm)? Does it come back to where it began, and if not, how far off?
- `joint head.pan -90`, then `90`. Is the swing 180°, measured with a protractor or a folded sheet of paper?
- If the swing is more than about 5 % off 180°, a second point per leg has to be designed and added to the command before the leg week's check can be relied on.

## When to build
Nothing here can run on the robot before the legs are on. `CLAUDE.md` says to add nothing that only a simulator can check until bench steps 1b to 11 have reported back. **The owner chose A on 23 December 2026.**

| Choice | What happens | For | Against |
|---|---|---|---|
| **A. Build now, merge after the check** (chosen) | part A is built this week in a pull request that stays open. It goes to the Pi only after bench steps 2 to 5 have passed on `main`'s code, and is merged once checks 1 to 3 pass | this step is ready on the day the legs are calibrated, so the comparison with Freenove's is made in the same sitting without moving the robot. Nothing lands on `main` unchecked, and the first power to the legs runs on code that is already there | a week of code that only a pretend robot has run. If bench step 4 shows the servo maths wrong, it is fixed underneath this code |
| B. Wait | nothing is built until bench steps 4, 5 and 8 have passed | the rule as written | this step is tried days later in a second sitting, with the robot put back on the sheet |
| C. Now, only what needs no servo | the first half of part A now (the file, undo, `show`); the command itself after steps 4, 5 and 8 | everything built can be checked without power | as B |

## Licences

The owner's rule: every library or tool this step needs must be one anyone may use, change and pass on.

| Needed for | What | Licence |
|---|---|---|
| The command, the file, the sheet | Python's standard library (`termios`, `tty`, `select`, `signal`, `json`, `math`) | PSF-2.0 |
| The servo power pin and the buzzer, as today | gpiozero 2.0.1, lgpio 0.2.2 | BSD-3-Clause; the Unlicense (public domain) |
| The servo boards and the cells' reader, as today | Linux's own `/dev/i2c`, through this program's code | this repository: Apache-2.0 |
| The tests | pytest 9.2, Hypothesis 6.177 | MIT; MPL-2.0 |

- Licences were read on PyPI on 23 December 2026.
- **No new package is installed on the Pi.**
- **Freenove's printed sheet is a part of the kit, not code.** The table of distances above replaces it for anyone without one.
- **The comparison in the leg week runs Freenove's server and client once more.** That is a check, not a need: after it, nothing in calibrating this kit uses their code.

## Tests

- **New behaviour comes with tests,** listed per part below. None needs a robot.
- **Time is a number the tests move forward themselves:** the ten steps a second, the hop, the 5 minutes without a key and the cells' 2 s and 10 s are tested with a clock and a sleep that are handed in, never with real waiting.
- **Tests that read a neighbouring part's real output:**

| The real file | Written by | Read by | Can exist |
|---|---|---|---|
| `calibration.json` and `calibration.previous.json` | the real `calibrate` (keys fed in) and the real `import-calibration` | the real `RobotModel.load`, `calibrate show` and `calibrate undo` | now |
| A `calibration.json` in today's form, with only `source` and `offsets_deg` | today's `save_calibration` | the new `show`, `undo` and `RobotModel.load` | now |
| A folder copied by the real `deploy.sh --to` | `deploy.sh` | a test that the previous file is still there, unchanged | now |
| The terminal | a real pseudo-terminal of the operating system | the real key reader: Ctrl+C, a closed terminal, a held key | now |
| `calibration.json` as `calibrate` wrote it on the Pi | step 6 of the check | a test that the servo angles of `pose calibration` from it never change by accident. Kept in `code/tests/data/` | the week of 28 December |
| `point.txt` as Freenove's client wrote it for this robot | their client, in step 3 of the check | `import-calibration` and `calibrate show`. It is 18 numbers measured on the owner's robot, not their code | the week of 28 December |

- **Every ruler check in this file was tried against the faults it names,** with the leg maths, before its limits were written down: the fault was put in, and the check had to fail. Where it doesn't, the table says so. The briefs ask the same of any check they add.

## The build

Each part is a brief for a fresh build session (Opus at Extra), on its own branch, in a draft pull request.

**For every part:**
- Read `CLAUDE.md` and this file first. Nothing may power a servo: the owner does that, at the bench, after a "go".
- Read facts from Freenove's code; never copy it.
- Commit and push at each passing milestone, or about every 20 minutes.
- Timing tests run on a clock that is handed in. At least one test reads a neighbouring part's real output (the table above says which).
- A full test run on the owner's Mac goes through the rig lock, in the background.
- Before a failed CI job is taken for a fault in the code, read its annotations.
- **Before touching `bench-test.md`, ask the bench sitting's session or the steward:** the sitting changes that file too.
- The pull request is opened as a draft, gets `/architect:review quick` before it is marked ready, and is never merged by a session.

### Part A: the command, in two milestones, by one session

**Milestone 1: the file, undo and `show`.** Powers nothing.
- `code/crab/model.py`:
  - `save_calibration` also writes `made`, `robot`, `heights_from`, `hips_above_sheet_mm`, `placed` and `feet_mm`, first copies the old file to `calibration.previous.json`, and replaces the file in one move (write beside it, then rename);
  - points from offsets, the opposite of `offsets_from_stock_points`, so that an old file or an imported one can be shown as six points;
  - a new `[calibration]` table in the robot file: `max_offset_deg = 35`, `mark_offset_deg = 8`, `max_press_mm = 20`, `idle_s = 300`;
  - correct the comment that says the import differs from the stock code by at most half a degree;
  - say in the robot file's header and in `tests/test_stock.py` that Freenove's z = 0 is the surface the body lies on, so every "stock" height is how far the belly is raised, and rewrite the robot file's comment on `rest_height_mm`, which still calls a low value harmless.
- `code/crab/__main__.py`: `calibrate show` and `calibrate undo`. `show` prints both files as points and offsets with their differences, which legs were placed, and, when the hip height is known, where the tips are in `pose stand` at the current `height_mm`. `import-calibration` writes through the new `save_calibration`, and is otherwise unchanged. `pose calibration` is unchanged.
- `code/deploy.sh` and `code/.gitignore`: also leave `calibration.*.json` alone. The repository is public.
- **Tests:** points → offsets → points comes back the same for random points (Hypothesis); a file in today's form still loads, shows and can be undone; undo twice is where it began; an interrupted write leaves the old file whole; `deploy.sh --to` leaves both files alone; what `show` prints for standing matches the table in this file for hip heights of 20, 25 and 30; `test_stock.py` passes unchanged.

**Milestone 2: `python3 -m crab calibrate`,** as "The procedure" and "Safety" describe it.
- A new `code/crab/calibrate.py` holds everything that needs no terminal and no robot: the six points, a nudge and its limits, the offsets after it, which legs are marked right. It takes the keys, the clock and the body as things handed in.
- `code/crab/__main__.py` gets the command: `--hips` (required), `--fresh`, `--sim`, the Enter before power, the terminal in a mode where Ctrl+C still works, the screen, and letting go on every ending.
- **`pose` and `joint` are not touched.** The command has its own holding loop, which reads the cells the way `_hold_until_told` does and differs in one thing: it lets go on flat cells or a lost reading. The two loops are made one only after bench steps 4 to 9 have passed on the robot.
- **A hung or failing servo board:** the rule is in the board driver (`write_servos` in `code/crab/hardware/pi.py`) and on `main` since 23 December 2026, so milestone 2 starts from `main`. The holding loop calls `write_servos` at least every 0.1 s while servos have power, also when no angle changes, as `pose` does with `LOOK_S` and `LOOKS_PER_READING` in `code/crab/__main__.py`. `write_servos` raises an `OSError` when a board or the bus is lost, and a `BoardReset` when a board has reset itself. Let go with `_let_go(hw)` from `code/crab/__main__.py`, not with `hw.close()` directly: it also says how to go on when servo power had to be locked off, and returns False then. `_hold` shows the order. One message on a hung bus can take 0.3 s at worst, so the screen and the keys must not wait on it for longer than that. Two tests: with a stand-in bus that hangs, power is off within 0.5 s on the handed-in clock; and with a board that can't be told to stop, the command ends with exit code 1 and prints how to go on, as `_hold` does.
- **Switch S2:** the program can't see it ("Safety"). The line that asks for Enter says that S2 must be on already. No test pretends the command notices S2: on the pretend robot a servo supply that is off looks exactly like one that is on.
- **The safety table above is the specification.** Every cell of it gets a test.
- **Tests:** every cell of the table, on the pretend robot with keys and time handed in; a leg not marked right is never saved, and a saved leg is never changed by saving another; no run of keys can pass the limits, and no nudge moves a servo by more than a step allows (Hypothesis); `--sim` writes nothing; with a real pseudo-terminal: Ctrl+C, a closed terminal and a held key each end with every channel sent "no signal", the supply off and the terminal put back as it was; the file it saves is read by the real `RobotModel.load`.
- **Documents:** `software.md` (the commands); `bench-test.md` (ask first): the check as steps and its rows in the table. Step 6 already has the rule for `rest_height_mm`; `CLAUDE.md` (`calibrate` in the "go" rule); `roadmap.md` (the calibration row).
- **Its check on the robot:** "The check on the built robot", all of it.
- **Not in this part:** the pad, the app, the head, a second point per leg, heights from the hips, any change to how the robot stands.

### Part B: the sheet (proposed for later)

**Goal:** `python3 -m crab calibration-sheet`, for a robot without the kit's paper and for later bodies. Touches no servo code.

- A new `code/crab/sheet.py`: an SVG file at 1:1 in millimetres with six marks and rings 2 mm apart, the X and Y arrows at each, the six hips, a line from each hip to its mark, the body's two middle lines, "front", and a 100 mm bar each way. `--table` prints the marks and the distances between them. An outline of the body is drawn only if the robot file has one (`[body] outline_mm`, optional).
- For this kit it is 450 mm wide and 380 mm long between the outer marks, which fits A2 paper at a print shop. A laser cutter can engrave the same file on a board.
- **Tests:** every mark is 140 mm from its hip and within 1 mm of the kit's sheet as measured on 23 December 2026; the two sides mirror each other; the file says its size in millimetres and its bars are 100 mm long; a robot file with longer legs and a wider body gives a sheet that still holds all its marks; `--table` matches the distances in this file.
- **Its check, which needs no robot:** print it at 100 %, or engrave it. Measure both bars and the five distances of the table above with a ruler: each within 1 mm. Lay it over the kit's sheet against a window: every mark within 1 mm.

### Left for later, and not designed here

- **Heights from the hips,** after the first walk (bench step 11): the offsets are worked out again from `feet_mm` and `hips_above_sheet_mm`, with no new calibration, and in the same change the standing numbers are raised by the hip height, so that the robot stands as before. Its check: one metre is timed before and after. On Freenove's reading a sideways step is about 8 % short, so the robot should be that much slower than the settings work out.
- **Nudging with the pad.**
- **The head's two servos.** The file can already hold their offsets; nothing measures them.
- **A second point per leg, or the joint-by-joint way against a set square or a cut jig:** when check 2 fails while check 1 passes, and when the legs get more joints.

## The owner's choices
Put to the owner on 23 December 2026 with the recommendation first, and answered the same day:

| Choice | The owner chose | The other way |
|---|---|---|
| **1. How the robot stands the first time, in the leg week** | **as the kit's own program stands it:** heights counted from the sheet, `rest_height_mm` at 0, and heights from the hips as a later change (recommended) | heights from the hips from the start, with the standing numbers raised by the hip height |
| **2. Freenove's own calibration in the leg week** | **theirs first, then this one, compared foot by foot** | only if this step fails its ruler checks (recommended, because theirs needs their installer on the Pi and their client on a computer) |
| **3. When to build** | **A: now, merged after the check** (recommended) | B: wait for the legs. C: now, only what needs no servo |

Proposed without asking, and easy to turn round: the keyboard first and the pad later; the kit's own sheet now and part B later.

**Still open:** the measurement with a loose servo ("To measure with one loose servo" above). It waits until a servo moves at all: on 23 December 2026 none did, cause open (the bench sitting's pull request 27). The steps are in this file. The bench sitting's session was asked on 23 December 2026, and bench step 1i has had them since that day.

## Sources

- Freenove's repository at commit b7d228c (7 March 2026): <https://github.com/Freenove/Freenove_Big_Hexapod_Robot_Kit_for_Raspberry_Pi> (`Code/Server/control.py`, `Code/Client/Main.py`, `Calibration_Graph.pdf`) and their tutorial, section 4.2.4: <https://docs.freenove.com/projects/fnk0052/en/latest/>
- How other open robots with hobby servos calibrate, as found on 23 December 2026 and not checked again:
  - a printed sheet with foot marks: SunFounder PiCrawler (0.2 a key, offsets limited to ±20) <https://docs.sunfounder.com/projects/pi-crawler/en/latest/python/calibrate.html>
  - a shaped ruler: Petoi Bittle (whole degrees; past ±9° move the horn) <https://docs.petoi.com/arduino-ide/calibrate-the-joints-with-arduino-ide>
  - by eye against a straight pose, feet in the air: Stanford Pupper (1° a key) <https://pupper.readthedocs.io/en/latest/guide/calibration.html>
  - two angles per joint, which also catches a servo that turns too far: SpotMicro <https://github.com/cruil/spotMicro/blob/master/servo_calibration.md>
  - none of them gives a measured accuracy.
- How well a cheap servo repeats, one informal test of a small one (SG90): about 1.2° apart when the same angle is reached from either side <https://forum.arduino.cc/t/sg90-accuracy-tested/683299>. Nothing sound was found for the MG996R.
- The deep review of this design, 23 December 2026: two reviewers, 26 findings, all answered in olinesn/crab-robot#26.
