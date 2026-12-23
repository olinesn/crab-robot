# A calibration step of the robot's own

A design, written on 23 December 2026. **Nothing here is built, and nothing here has run on the robot:** it has no legs yet. Calibration is the one step that still needs Freenove's code ([roadmap.md](roadmap.md), "All necessary code open source and shareable"). This file says how the program does it by itself, how that is proved on the built robot, and how the build is split.

## The design in a few lines

- **One new bench command, `python3 -m crab calibrate`,** run from a terminal on the Pi, like `pose` and `joint`.
- **The robot lies on its belly on the calibration sheet.** The command holds every foot 10 mm above its mark. The owner picks a leg and moves its foot 1 mm at a time with the arrow keys until the tip touches the middle of the mark. `s` saves.
- **The marks are where the robot file says the feet rest:** 140 mm out from each hip. The kit's printed sheet has them there to within 0.5 mm, so it serves as it is. A second command, `calibration-sheet`, draws the same sheet from the robot file for a robot that has none.
- **The result is what the program already reads:** joint offsets in `calibration.json`. The file it replaces is kept, and one command puts it back.
- **It counts the hips' height above the sheet,** which Freenove's calibration leaves out (see the two findings below).
- **No new library.** Nothing changes in the app, the state message, `code/crab/hardware/`, the 50 times a second loop or the robot program's stop rules.
- **Proved on the robot in the week of 28 December** by three ruler checks and a foot-by-foot comparison with Freenove's calibration, made in the same sitting without moving the robot ("The check on the built robot").

## What Freenove's calibration does

Read on 23 December 2026 from Freenove's code (`Code/Server/control.py`, `Code/Client/Main.py`, at their commit b7d228c of 7 March 2026), their paper `Calibration_Graph.pdf` and section 4.2.4 of their tutorial with its three pictures. Their code is CC BY-NC-SA 3.0: facts were read from it, nothing is copied, and nothing of theirs was run.

- **The steps:** lay the paper on a level table, put the robot on its printed outline, connect the client, press "Calibration", nudge each of the six legs until its foot is on its mark, press "Save".
- **One press moves a foot 1 mm** along x, y or z of that leg: x out from the hip, y anticlockwise seen from above, z up. The paper prints these three arrows at every mark. There is no limit on the values.
- **`point.txt` holds six lines,** legs 1 to 6 (RF, RM, RR, LR, LM, LF), each the x, y, z the foot was told when it sat on its mark. As shipped every line is 140, 0, 0.
- **The correction** of each joint is the joint angle for that point minus the joint angle for (140, 0, 0). `import-calibration` reads the file the same way: leg order, signs and formula agree with theirs to a millionth of a degree when their rounding is left out.
- **The paper** is a drawing at 1:1 for A2 paper, with a 100 mm bar to check the print. It shows the body's outline and six dots of 6 mm. Each dot is 140.0 mm from its hip. The dots are within 0.5 mm of where our robot file puts the feet (their corner hips are drawn at 93.8 mm and 35.9°; ours are 94 mm and 36°).
- **The body rests low over the paper and the feet touch it,** judged from their photo. Nothing fixes the body or the height of the feet: both are by eye.
- **The tutorial gives no tolerance** and doesn't say what to do with a leg that is far off. Its picture of the window shows corrections of up to 45 mm, which work out to 12 to 27° at the knee on the four legs worked out. Whether that was a finished calibration is not known.
- **The head takes no part.**
- **The servo in their photo is marked MG996R.** That type has 25 teeth on its shaft, so a horn can be moved in steps of 14.4°. Check the mark on this kit's servos.

### Two findings that reach beyond this design

**1. Their calibration hides the hips' height in the joint offsets.**
- Without a correction, z = 0 means "foot level with the hip's lift axis". But the reader lowers each foot until it touches the paper, with the body lying on it. If the lift axis is h mm above the paper, a perfectly built robot ends at (140, 0, −h), not at (140, 0, 0).
- Their code takes that as a fault of the joints. From then on "z = 0" is the paper, and every height is h too low.
- **`import-calibration` inherits this.** With h = 20 mm the import gives every leg about −11.4° at the lift joint and −1.3° at the knee. Asked to stand with the hips 45 mm up and the feet 140 mm out, the robot would really stand about 65 mm up with its feet 131 mm out. Worked out with this program's own leg maths.
- **The walk then no longer matches the floor.** With h = 25 mm a foot told to travel 70 mm level along the floor really travels about 65 mm when it moves sideways to its leg. When it moves along its leg it travels about 68 mm and sinks or rises by about 15 mm on the way, because the whole leg is tilted by the false 14.5° at the lift joint. Legs that point different ways then push against each other in every step. Freenove's own walk has the same tilt, and their robot walks: how much it costs this walk is not known.
- **How sure:** the maths is certain. That h is well above 0 is a reading of their pictures: the window in the tutorial shows z from −22 to −37 mm on all six legs. Bench step 6 measures h (`rest_height_mm`; the robot file guesses 20 mm).
- **This design's answer:** aim at (140, 0, −h). `import-calibration` can read their file the same way ("The result").

**2. Their rounding can leave an imported calibration a few millimetres off.**
- Their server rounds every joint angle to a whole degree, and two in-between values to two decimals. This program doesn't round.
- For the same `point.txt` the two can differ by up to 0.5° at the hip's turn joint, 1.4° at the lift joint and 1.1° at the knee: up to about 3 mm at a foot. The comment in `model.py` says half a degree; that holds for the turn joint only.
- So bench step 5 can show feet up to about 3 mm beside their marks with nothing wrong in either program. A calibration made with this program's own maths doesn't have that gap: what the owner sees is what is saved.

## The procedure

**In front of the owner:** a level table, the sheet, the robot, a laptop with a terminal logged in to the Pi, a strip of ordinary paper, a ruler. It should take 10 to 15 minutes.

**Before:**
- Bench steps 2 to 4 have passed: the chips answer, the cells read right, and the assembly pose shows that every horn is on the right notch.
- **Bench step 6 comes before this, not after it:** lay the robot on its belly, measure from the table up to the lift axis of the two middle legs and one front leg, and put the average in `local.toml` as `rest_height_mm`. The three should agree within 1 mm. It needs no power.
- The robot program is stopped. From bench step 9 on, stopping it waits for the owner's "go".

**The steps:**
1. Lay the sheet on the table and the robot on it, belly down, lined up on the outline, legs spread.
2. The owner says "go" in chat, with a hand near switch S2. Then, in the terminal on the Pi: `python3 -m crab calibrate`.
3. The command reads the cells as `pose` does, says what is about to move, and waits for Enter. Then the servos get power one after another, and every foot goes to 10 mm above its mark.
4. **For each leg:** press its number, 1 to 6. Its foot dips once, so that it is clear which one moves.
   - `d` lowers the foot 1 mm, `u` raises it. Lower it until the strip of paper under the tip is just caught: it drags but pulls out.
   - The arrow keys move it on the sheet: ↑ and ↓ along the sheet's X arrow (out and in), ← and → along its Y arrow and against it.
   - Raise it 1 mm before a sideways move, so that it doesn't drag the sheet.
   - `t` lifts the foot 10 mm and sets it down again. **A foot is right when** it comes down with its tip on the middle of the mark, seen from straight above, and catches the strip.
5. `s` shows the six legs with their offsets and any warning, and asks `y`. It writes the file and keeps holding, so the feet can be looked at once more. `q` lets go.
6. **Look again from the file:** `python3 -m crab pose calibration`. Every foot sits on its mark and catches the strip.
7. Start the robot program again: it reads the file when it starts.

**The screen** shows what each foot is told, in the same three numbers Freenove's window shows, so the two can be compared number for number:

```
Calibration: Freenove Big Hexapod (FNK0052). Hips 27 mm above the sheet. Servo cells 7.9 V (ok).

      leg   out  left    up       turn   lift   knee   (degrees)
  1   RF    143     4   -25       +1.6   +0.2   -1.8
> 2   RM    138    -3   -27       -1.2   +0.6   +1.3
  3   RR    140     0   -17        0.0   +6.1   +1.4   not lowered yet
  ...
1-6 leg   arrows 1 mm on the sheet   u d up, down   U D 5 mm   t tap
0 this leg back to where it began   s save   q let go and leave   Ctrl+C lets go at once
```

- **A perfectly built robot ends at 140, 0, −27** (minus its own hip height) on every leg.
- **How small a nudge is:** 1 mm. One count of the servo board is 4.88 µs, which is 0.44° of a servo, or about 1 mm at a foot 140 mm out. A smaller nudge would often move nothing. `U` and `D` move 5 mm, for the way down.
- **It starts from the calibration the robot already has,** so a second go only refines. `calibrate --fresh` starts from none.
- **`calibrate --sim`** runs the same screen on the pretend robot, to learn the keys. It writes nothing.

**Why a terminal and a keyboard, not the pad or the app:**
- It is one more bench command beside `pose` and `joint`, and it lets go the way they do: Ctrl+C, a closed window, a lost connection.
- The app would need a new mode in the 50 times a second loop, new messages, and every stop rule of the robot program thought through again for a robot that is powered but not standing. That is the most code for the least gain.
- The pad would let the owner look at the foot instead of the screen. It can be added to the same command later, if the keyboard turns out clumsy at the bench. It is not in the first build.

## The target

- **A mark is at `foot_radius_mm` (140) out from its hip, along the way the leg points,** on the surface the body lies on. Every number comes from the robot file, so a bigger body gets its sheet from its own file.
- **The kit's printed sheet is used as it is.** Its marks agree with the robot file within 0.5 mm. That is a measurement of a part of the kit, like a leg's length. The sheet itself is Freenove's drawing: it is not copied into this repository or traced.
- **`python3 -m crab calibration-sheet` draws the program's own,** for a robot without the kit's paper and for later bodies:
  - an SVG file at 1:1 in millimetres: six marks with rings 2 mm apart, the X and Y arrows at each, the six hips, a line from each hip to its mark, the body's two middle lines, "front", and a 100 mm bar each way;
  - `calibration-sheet --table` prints the marks and the distances between them, to check any sheet with a ruler or to draw one by hand;
  - for this kit it is 450 mm wide and 380 mm long between the outer marks, which fits A2 paper at a print shop. A laser cutter can engrave the same file on a board.
- **No part is needed,** so the laser cutter and the acrylic stay free. A sheet is enough because the feet touch it: there is nothing to sight across.
- **Lining the body up exactly matters little.** A body 3 mm off its outline shifts all six marks the same way, which only moves where the program thinks the body's middle is. The feet are still right against each other, which is what the walk needs. The cost at the feet is well under a millimetre.

**Distances between the marks, from the robot file** (for a ruler):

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
    "sheet_below_hips_mm": 27,
    "feet_mm": {"RF": [143, 4, -25], "RM": [138, -3, -27]},
    "offsets_deg": {"RF.coxa": 1.6, "RF.femur": 0.2, "RF.tibia": -1.8}
  }
  ```
  - The program reads only `offsets_deg`, as now, so files written before this still load.
  - `feet_mm` is what each foot was told when it sat on its mark. With `sheet_below_hips_mm` the offsets can be worked out again without powering anything, should the hip height turn out to have been measured wrong.
- **An offset is** the joint angle for the point the foot was told minus the joint angle for the mark, (140, 0, −hip height). That is the formula `import-calibration` already uses, with the mark's real height in place of 0.
- **Undoing a bad one:**
  - Every write first copies the file it replaces to `calibration.previous.json`.
  - `python3 -m crab calibrate undo` swaps the two, so a second undo brings the new one back.
  - `python3 -m crab calibrate show` prints both, and the difference foot by foot. Neither powers anything.
  - With no file at all the robot runs uncalibrated, as it does today.
- **A draft:** while the owner nudges, the six points are kept in `calibration.draft.json`. If the connection drops, the next `calibrate` offers to go on from there. `calibration.json` changes only on `s`.
- **`import-calibration point.txt` stays,** for someone who used Freenove's tool, and gets the same undo. Two ways to read their file:
  - **as their pictures show the paper was used** (proposed as the default): the feet touched the paper with the hips `rest_height_mm` above it. The hips' height is then taken out of the offsets, and heights and reach are real;
  - **`--as-freenove`:** exactly as their server reads it, with z = 0 at the paper. The robot then stands higher than `height_mm` says by its hip height.
  - Both put the feet on the marks with the same servo angles, so bench step 5 looks the same either way. Only the ruler tells them apart ("The check on the built robot", check 2).
- **`pose calibration` holds the feet on the marks, touching the sheet,** in place of today's "140 mm out and level with the hip". With a calibration imported the old way those are the same servo angles.

## Safety

**Everything under the "go" rule applies.** `calibrate` powers all 18 leg servos and the head's two, so it joins `pose` and `joint` in that rule: the owner's "go" in chat, a hand near S2, and from bench step 9 on a "go" for stopping the robot program first.

**What limits a nudge:**
- One key is one step of 1 mm (5 mm for `U` and `D`), which turns a joint by about 1° at most (5°).
- At most ten steps a second. Keys that arrive faster are thrown away, not saved up, so a held key stops when it is let go and a pasted text can't run on.
- No joint's offset may pass 35° (`max_offset_deg` in a new `[calibration]` table of the robot file). The step that would is refused, with a short beep. The number is wide on purpose: the window in Freenove's tutorial works out to as much as 27° at a knee, so a tighter limit could refuse a real kit. It is set again from this robot's own values after the leg week.
- From 8° on the screen marks the joint. If it stands out from the same joint on the other legs, its horn is probably one notch off, and moving it is the cleaner cure (a notch is 14.4°). If all six show about the same, it is the kit's shape, and the offset is right.
- A step that would pass a joint's limit, or a servo's 0 to 180°, is refused the same way.
- The body lies on its belly the whole time, so nothing can fall. A foot told too far down lifts its corner of the body a little; `u` raises it.

**How the owner stops it:** `q`, Ctrl+C once, closing the terminal, and switch S2, which works whatever the software does. All of the first three end with the servos limp and unpowered, the draft kept and `calibration.json` untouched.

**Every input against every phase.** "As `pose`" means the code `pose` uses today, shared, not a copy.

| What comes in | Asking (no power yet) | Going to the pose (about 1 s) | Holding and nudging | Saving |
|---|---|---|---|---|
| No key | waits; no power | — | warns after 4 minutes, lets go after 5 (`idle_s`); draft kept | waits for `y`, under the same 5 minutes |
| A nudge key | ignored | ignored | one step, if inside the limits | counts as "no": back to nudging |
| A key held down, or pasted text | ignored | ignored | ten steps a second at most, the rest thrown away; ends at a limit | counts as "no" |
| A byte that is no key of ours | ignored | ignored | ignored | counts as "no" |
| Ctrl+C, `kill`, systemd | ends | lets go at once | lets go at once; draft kept | the file is whole: either the old one or the new one. Then lets go |
| The terminal goes (window closed, ssh lost) | ends | lets go, as `pose`: at once for a closed window, about 16 s for lost Wi-Fi | the same; draft kept | the same |
| Started without a terminal (`ssh pi '…'`) | refuses to start | — | — | — |
| Cells can't be read | not moving, as `pose` | — | one missed reading: nothing. 2 s: says so. 10 s (`unread_sit_s`): **lets go**; draft kept | the same |
| Cells read about 0 (S2 off) | not moving, as `pose` | counts as no reading | counts as no reading | the same |
| One low reading (a dip) | averaged, as `pose` | averaged | averaged over 3 s: nothing | nothing |
| The first reading after a gap | — | — | joins the average where it left off, as in the robot program | the same |
| Cells low | says so, goes on | — | says so once, goes on | goes on |
| Cells flat (averaged) | not moving, as `pose` | — | **lets go**; draft kept; won't start again until they are charged | saves first, then lets go |
| A reading stuck on one value | can't be told from steady cells. Nothing notices, as in the robot program. The 5 minutes without a key bound it | | | |
| One servo message fails | — | the next one tries again | the next one tries again, 20 times a second | the same |
| Messages fail for more than a second, or a board resets itself | — | servo power off; says why | servo power off; says why; draft kept | the same |

**The one place this differs from `pose`:** with flat cells, or no reading for 10 s, `pose` keeps holding, because letting go could drop a robot that stands. `calibrate` lets go, because the robot lies on its belly and nothing can drop. It is a new rule for a new command; no rule of the robot program or of `pose` changes. The coordinator is asked to look at this table before the build.

## What depends on this kit's shape

| What | Why | With a later body |
|---|---|---|
| One point per foot settles the whole leg | a foot's place has three numbers and the leg has three joints | a leg with more joints needs a second target for each extra joint, such as "last part upright" against a set square, and nudging joint by joint. The file doesn't change: it already holds one offset per named joint |
| The body lies flat with all hips at one height | the kit's bottom plate is flat | a body that can't lie flat needs blocks of a known height, and that height in its file |
| Nudging by eye | hobby servos don't say where they are | servos that report their angle ([roadmap.md](roadmap.md)) turn this round: the owner puts each limp foot on its mark by hand and the program reads the joints. The sheet and the file stay |
| Marks 140 mm out from each hip | `foot_radius_mm` and the hips in the robot file | read from that robot's file |
| Six legs on keys 1 to 6 | the robot file lists six | as many keys as the file has legs |
| The sheet fits A2 | this body's size | printed in tiles, or cut on a board |

**What one offset per joint can't catch:** a servo that turns a little more or less than 180° for the full range of pulses. The calibration is then right at the marks and drifts away from them. Check 2 below would show it. A second point per leg would measure it; that is not designed here.

## The check on the built robot (week of 28 December)

One sitting, with the legs on and bench steps 2 to 4 passed. Every step that powers a servo waits for the owner's "go". The owner writes the numbers into the bench table.

1. **Hip height** (bench step 6, moved up): three legs measured, the average into `local.toml`.
2. **Freenove's calibration,** as bench step 5 has it today: robot on the sheet, their server and client, nudge, Save. Copy their `point.txt` away. **Don't move the robot or the sheet from here on.**
3. Stop their server, then `python3 -m crab release`. Their server leaves the legs powered.
4. `python3 -m crab import-calibration point.txt`, then `pose calibration`. For each foot, note how far its tip is from the middle of its mark, in mm. This is bench step 5.
5. `python3 -m crab calibrate --fresh`: all six legs, then `s`. Note the minutes it took, and any key that did nothing or did too much.
6. `pose calibration` again, now from the new file: the same six distances.
7. `python3 -m crab calibrate show`: the six points of both calibrations and their differences.
8. **Away from the marks:** robot on a box, feet in the air, `pose stand`. With a ruler: tip to tip for RM–LM, RF–LF, RR–LR, RF–RR and LF–LR, and how far each tip hangs below its hip's lift axis.

**What passes, and what a failure means:**

| Check | Passes when | If not |
|---|---|---|
| **1. Its own result holds** (step 6) | every tip is within 2 mm of the middle of its mark and catches the strip | the command saved something other than what it held: a fault in this step. Undo, and don't use it |
| **2. The leg model holds away from the marks** (step 8) | tip to tip: RM–LM 450 mm, RF–LF and RR–LR 275 mm, RF–RR and LF–LR 379 mm, each within 4 mm. Each tip 45 mm below its lift axis, within 3 mm | if check 1 passed, the fault is not in the calibration step: a leg's length, the hip height, or servos that don't turn 180° for the full range of pulses. Tell the session which numbers. If the tips hang about 45 mm plus the hip height below, the hips' height is still inside the offsets |
| **3. It agrees with Freenove's** (step 7) | for every leg the two points differ by 4 mm or less in each of x, y and z. Their rounding alone explains about 3 mm | a difference over 5 mm on any leg: steps 4 and 6 say which of the two put that foot nearer its mark. If Freenove's is nearer, this step has a fault. If ours is nearer on that leg and fine on the others, their nudging of that leg was off |
| **4. Finding 1** | their six z values lie near minus the hip height (step 2 against step 1) | if they lie near 0, the feet were not lowered onto the paper, and `--as-freenove` is the right way to read that file |

- **The step is proved** when checks 1, 2 and 3 pass. From then on calibrating this kit needs nothing from Freenove.
- **Check 1 alone is not proof:** it shows the command reads back what it wrote, and both ends are this program. Checks 2 and 3 bring in a ruler and a second program.

**Worth measuring this week, with the one loose servo** (the sitting's step 1i, if the owner has time; it uses `joint`, so nothing new is needed): fix a straw or skewer of about 150 mm to the servo's arm, with a ruler behind its tip. `joint head.pan 0`, then `0.5`, `1`, `1.5`, `2`, and back down the same way. Does the tip move at every half degree (about 1.3 mm)? Does it come back to where it began? That says whether 1 mm is the right size for a nudge, and how well a foot can be placed at all.

## When to build

Nothing here can run on the robot before the legs are on. `CLAUDE.md` says to add nothing that only a simulator can check until bench steps 1b to 11 have reported back. The owner chooses:

| Choice | What happens | For | Against |
|---|---|---|---|
| **A. Build now, merge after the check** (proposed) | all three parts are built this week in pull requests that stay open. The sheet is checked with a ruler this week. The rest goes to the Pi for the sitting in the leg week, as open fixes already do, and is merged once checks 1 to 3 pass | the comparison with Freenove's calibration is best made in the same sitting, without moving the robot. That needs this step ready on the day the legs are calibrated. Nothing lands on `main` unchecked | a week of code that only a pretend robot has run. If bench steps 4, 5 or 8 show the servo maths wrong, it is fixed underneath this code |
| **B. Wait** | nothing is built until bench steps 4, 5 and 8 have passed | the rule as written | a second calibration sitting, days later, with the robot put back on the sheet. The comparison is then less exact |
| **C. Now, only what needs no servo** | part 3 (the sheet) and part 1 (the file, undo, the import) now. Part 2 (the command) after steps 4, 5 and 8 | everything built can be checked without power | as B for the comparison |

## Licences

The owner's rule: every library or tool this step needs must be one anyone may use, change and pass on.

| Needed for | What | Licence |
|---|---|---|
| The command, the file, the sheet | Python's standard library (`termios`, `tty`, `select`, `signal`, `json`, `math`) | PSF-2.0 |
| The servo power pin and the buzzer, as today | gpiozero 2.0.1, lgpio 0.2.2 | BSD-3-Clause; the Unlicense (public domain) |
| The servo boards and the cells' reader, as today | Linux's own `/dev/i2c`, through this program's code | this repository: Apache-2.0 |
| The tests | pytest 9.2, Hypothesis 6.177 | MIT; MPL-2.0 |
| The sheet | written as text by this program; opens in any browser | no library |

- Licences were read on PyPI on 23 December 2026.
- **No new package is installed on the Pi.**
- **The comparison in the leg week runs Freenove's server and client once more.** That is a check, not a need: after it, nothing in calibrating this kit uses their code. Their printed sheet is a part of the kit, not code; `calibration-sheet` replaces it for anyone without one.

## Tests

- **New behaviour comes with tests,** listed per part below. None needs a robot.
- **Time is a number the tests move forward themselves:** the ten steps a second, the dip, the 5 minutes without a key and the cells' 2 s and 10 s are tested with a clock and a sleep that are handed in, never with real waiting.
- **Tests that read a neighbouring part's real output:**

| The real file | Written by | Read by | Can exist |
|---|---|---|---|
| `calibration.json` and `calibration.previous.json` | the real `calibrate` (keys fed in) and the real `import-calibration` | the real `RobotModel.load`, `calibrate show` and `calibrate undo` | now |
| A folder copied by the real `deploy.sh --to` | `deploy.sh` | a test that the draft and the previous file are still there, unchanged | now |
| The terminal | a real pseudo-terminal of the operating system | the real key reader: Ctrl+C, a closed terminal, a held key | now |
| `point.txt` as Freenove's client wrote it for this robot | their client, in step 2 of the check | `import-calibration` both ways, and `calibrate show`. It is 18 numbers measured on the owner's robot, not their code. Kept in `code/tests/data/` | the week of 28 December |
| `calibration.json` as `calibrate` wrote it on the Pi | step 5 of the check | a test that the servo angles of `pose calibration` from it never change by accident | the week of 28 December |
| The kit's sheet, measured | the helper's measurement of their drawing, as six pairs of numbers | a test that `calibration-sheet` puts every mark within 1 mm of it | now |

## The build, in three parts

Each part is a brief for a fresh build session (Opus at Extra), on its own branch, in a draft pull request. Parts 1 and 3 can start together. Part 2 starts from part 1's branch. Parts 2 and 3 each add a command to `code/crab/__main__.py`: the second to land takes the other's lines in.

**For every part:**
- Read `CLAUDE.md` and this file first. Nothing may power a servo: the owner does that, at the bench, after a "go".
- Read facts from Freenove's code; never copy it.
- Commit and push at each passing milestone, or about every 20 minutes.
- Timing tests run on a clock that is handed in. At least one test reads a neighbouring part's real output (the table above says which).
- A full test run on the owner's Mac goes through the rig lock, in the background.
- Before a failed CI job is taken for a fault in the code, read its annotations.
- The pull request is opened as a draft, gets `/architect:review quick` before it is marked ready, and is never merged by a session.

### Part 1: the mark, the file and the import

**Goal:** the program knows where a mark is, keeps the file it replaces, can undo, and reads Freenove's file with the hips' height taken out.

- `code/crab/model.py`:
  - the mark for a leg: (`foot_radius_mm`, 0, −`rest_height_mm`) in the leg's frame;
  - `offsets_from_points(model, points, sheet_below_hips_mm)` and its opposite, points from offsets. `offsets_from_stock_points` stays and calls it with 0;
  - `save_calibration` writes `made`, `robot`, `sheet_below_hips_mm` and `feet_mm` beside `offsets_deg`, first copies the old file to `calibration.previous.json`, and replaces the file in one move (write beside it, then rename);
  - a new `[calibration]` table in the robot file: `max_offset_deg = 35`, `warn_offset_deg = 8`, `idle_s = 300`, `start_above_mm = 10`;
  - correct the comment that says the import differs from the stock code by at most half a degree.
- `code/crab/__main__.py`:
  - `calibrate show` and `calibrate undo`, which power nothing;
  - `import-calibration` takes the hips' height out by default, takes `--as-freenove` for the old reading, says which it used, and refuses the default when `rest_height_mm` is still the robot file's guess;
  - `pose calibration` holds the feet on the marks at the sheet's height.
- `code/deploy.sh`: also leave `calibration.*.json` alone.
- Documents: `software.md` (the commands), `bench-test.md` (step 6 before step 5; step 5 says the feet touch the sheet; new rows in "Numbers to bring back").
- **Tests:** the two readings of one `point.txt` give the same servo angles at the marks and differ by the hip height when standing; points → offsets → points comes back the same for random points (Hypothesis); a file written before this still loads; undo twice is where it began; an interrupted write leaves the old file whole; `deploy.sh --to` leaves all three files alone; `test_stock.py` passes unchanged.
- **Its check on the robot:** steps 1, 4 and 8 of the check, and check 4.
- **Not in this part:** anything that powers a servo, and the interactive command.

### Part 2: the command

**Goal:** `python3 -m crab calibrate`, as "The procedure" and "Safety" describe it. Starts from part 1's branch.

- A new `code/crab/calibrate.py` holds everything that needs no terminal and no robot: the six points, a nudge and its limits, the offsets after it, the warnings, the draft. It takes the keys, the clock and the body as things handed in.
- `code/crab/__main__.py` gets the command: the Enter before power, the terminal in a mode where Ctrl+C still works, the screen, `--fresh`, `--sim`, and letting go on every ending through the code `pose` already uses.
- **The cells' watch that `pose` has is moved into one place and used by both,** with one switch: `pose` keeps holding on flat cells or a lost reading, `calibrate` lets go. `pose` and `joint` must behave exactly as before: their tests pass unchanged.
- **The safety table above is the specification.** Every cell of it gets a test.
- **Tests:** every cell of the table, on the pretend robot with keys and time handed in; a nudge never moves a servo by more than the step allows, and no run of keys can pass the limits (Hypothesis); the draft survives an ending and is offered again; `--sim` writes nothing; with a real pseudo-terminal: Ctrl+C, a closed terminal and a held key each end with the servos released and the terminal put back as it was; the file it saves is read by the real `RobotModel.load`.
- **Documents:** `software.md` (the command), `bench-test.md` (the check as steps, its rows in the table), `CLAUDE.md` (`calibrate` in the "go" rule), `roadmap.md` (the calibration row).
- **Its check on the robot:** steps 5 to 7 of the check, and checks 1 to 3.
- **Not in this part:** the pad, the app, the head, a second point per leg.

### Part 3: the sheet

**Goal:** `python3 -m crab calibration-sheet`, as "The target" describes it. Touches no servo code and can start at once.

- A new `code/crab/sheet.py`: the marks, hips and lines from the robot file, written as an SVG at 1:1 in millimetres, and the table of distances. An outline of the body is drawn only if the robot file has one (`[body] outline_mm`, optional; this kit's file gets none unless the owner measures it).
- **Tests:** every mark is 140 mm from its hip and within 1 mm of the kit's sheet as measured; the two sides mirror each other; the file says its size in millimetres and its 100 mm bars are 100 mm long; a robot file with longer legs and a wider body gives a sheet that still holds all its marks; `--table` matches the distances in this file.
- **Its check, which needs no robot:** print it at a print shop at 100 %, or engrave it. Measure both 100 mm bars and the five distances of the table above with a ruler: each within 1 mm. Lay it over the kit's sheet against a window: every mark within 1 mm.
- **Not in this part:** tiles for a home printer, unless the owner asks.

### Left for later, and not designed here

- Nudging with the pad.
- The head's two servos. The file can already hold their offsets; nothing measures them.
- A second point per leg, to measure servos that don't turn exactly 180°.
- The joint-by-joint way that legs with more joints will need.

## The owner's choices

Proposed on 23 December 2026, each with the recommendation first. **None is chosen yet.**

1. **When to build:** A (now, merged after the check), B (wait) or C (now, only what needs no servo). See "When to build".
2. **How `import-calibration` reads Freenove's file:** with the hips' height taken out by default and `--as-freenove` for the old way, or left as it is.
3. **The sheet:** use the kit's printed one now and build `calibration-sheet` as part 3, or leave part 3 until a body needs it.
4. **Nudging:** the keyboard in a terminal first and the pad later if needed, or the pad in the first build.

## Sources

- Freenove's repository at commit b7d228c (7 March 2026): <https://github.com/Freenove/Freenove_Big_Hexapod_Robot_Kit_for_Raspberry_Pi> (`Code/Server/control.py`, `Code/Client/Main.py`, `Calibration_Graph.pdf`) and their tutorial, section 4.2.4: <https://docs.freenove.com/projects/fnk0052/en/latest/>
- How other open robots with hobby servos calibrate, as found on 23 December 2026 and not checked again:
  - a printed sheet with foot marks: SunFounder PiCrawler (0.2 a key, offsets limited to ±20) <https://docs.sunfounder.com/projects/pi-crawler/en/latest/python/calibrate.html>
  - a shaped ruler: Petoi Bittle (whole degrees; past ±9° move the horn) <https://docs.petoi.com/arduino-ide/calibrate-the-joints-with-arduino-ide>
  - by eye against a straight pose, feet in the air: Stanford Pupper (1° a key) <https://pupper.readthedocs.io/en/latest/guide/calibration.html>
  - two angles per joint, which also catches a servo that turns too far: SpotMicro <https://github.com/cruil/spotMicro/blob/master/servo_calibration.md>
  - none of them gives a measured accuracy.
- How well a cheap servo repeats, one informal test of a small one (SG90): about 1.2° apart when the same angle is reached from either side <https://forum.arduino.cc/t/sg90-accuracy-tested/683299>. Nothing sound was found for the MG996R.
