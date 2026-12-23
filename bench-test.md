# First bench test

Commands are in [software.md](software.md). Nothing here has run on the real robot yet, so go in order: the first steps need no robot, the next ones move nothing, the middle ones move one thing at a time with the feet in the air, and only the last ones walk. Write the numbers down in the table at the end.

Keep a hand near switch **S2 (LOAD)**: it cuts servo power whatever the software is doing.

**Keep Freenove's own software on the Pi.** It is the one program known to walk this kit. If a step fails here, run theirs (with this program stopped) to tell a fault in the robot from a fault in this code.

## Before the robot: on any computer

- [ ] **1. The app with no robot:**
  - Run `python -m crab --sim` and open the page on the computer, then on your phone.
  - Pair the Xbox pad with the phone and press a button.
  - Pass: Stand up works; both touch sticks and both pad sticks move the drawn legs and the test card; LT/RT turn; B and STOP drop it to "resting".

## Before the robot is built: the Pi, the pad and the phones

This needs only the Pi 5, the Xbox pad and your phones. Do it first. It tries the parts most likely to go wrong (the pad on a Pi 5, the setup script, real phones) while a problem costs minutes.

- [ ] **1b. The Pi drives a pretend robot:** (done on 22 December 2026, except one thing for a later sitting, on the pretend robot: the second phone, an iPhone)
  - Copy the code to the Pi and run `bash setup_pi.sh` there, then reboot. Write down the PIN it shows at the end.
  - `python3 -m pytest -q`: the program's own tests, with the web library the Pi really has. They move nothing and leave the PIN and settings alone. Pass: "passed", none "failed". About ten are skipped, which is right: the phone app's tests need Node.js, and two tests read this checklist; neither is on the Pi.
  - `python3 -m crab check`. Pass for now: I2C speed 400 kHz. The servo boards and the battery reader read MISSING while the Pi is not on the robot's board. If it already is, they read found, also with no cells in: that is fine too. The camera may read "none found" even when plugged in: Freenove's own setup, done when you build the kit, sets it up.
  - Pair the pad with the Pi ([software.md](software.md)). `check` then lists it.
  - With the Pi on the robot's board and no cells in, `check` calls both pairs of cells "absent": about 0.1 V for the servos and 4.0 V for the Pi, which is its USB supply.
  - `python3 -m crab --sim`, then open `http://<the Pi's name>.local:8080` on each phone, on the Wi-Fi the robot will use. Give the PIN.
  - Pass: A on the pad stands the drawn robot up and the pad rumbles; the left stick walks it and the right stick turns the test card; the screen says "the robot's pad is driving".
  - Do both checks of step 12 here: 30 s of steady stick, then the pad switched off mid-walk.
  - On each phone: note the delay shown, switch to another app for a minute and come back, and add the page to the Home Screen.
  - Drive by pad for 3 minutes without touching the phone. If the phone locks, the video stops: set its auto-lock longer.
  - Run `check` once more with the pad on: under its name it says "answers when asked", and the camera reads "ov5647". If the pad doesn't answer, tell the session. The camera: on 22 December 2026 it read "none found" because its ribbon cable wasn't seated well, not because Freenove's setup was missing: shut the Pi down, unplug it, seat the cable again, and start the Pi. It only looks for a camera when it starts.
  - The Pi's USB supply: a 3 A one was too weak for a moment just after the Pi started, twice on 22 December 2026 (about 2 s, then 6 s), and never later. The official 5 A one, in use since 23 December 2026, was not: `0x0` 3 and 37 minutes after a start, with 5.16 and 5.15 V at the Pi. `vcgencmd get_throttled` shows `0x0` if it has not happened since the last start.
  - If a phone can't open the page at all, see "No shared Wi-Fi" in [software.md](software.md).

## Before the legs: sensors, the service, the first servo

Added on 23 December 2026, for the days before the legs go on. 1c to 1g need no cells; 1h to 1j do. The program is still not switched on for good: 1f starts it once and stops it again.

**The Pi runs from its USB cable or from switch S1 (CTRL), never from both.**
- Nobody has checked that this board allows both at once, and Freenove's tutorial doesn't say. The two do meet on the board: on USB alone, with no cells in, the reader sees 4.0 to 4.1 V where the Pi's cells belong.
- **In this whole section the Pi stays on USB, S1 stays off, and the Pi's own pair of cells stays out.** Only the servos' pair goes in, from 1h.
- To change over later: `sudo poweroff`, wait for the Pi's light to turn red, unplug the cable, and only then S1 on.

**Before switch S2 (LOAD) goes on, every time.** The program can't see S2: on this board the battery reader measures the cells ahead of it (measured on 23 December 2026). With S2 off, `pose`, `joint` and Stand up go ahead as if the servos had power, and when S2 comes on they all jump at once. So:
- Run `python3 -m crab release` first, with no program running. It ends with "Servos released."
- Never switch S2 on while a command or the program is holding a pose.
- After an emergency S2-off, end the program before S2 goes on again, then run `release`.

**With no program running, the servos have power whenever S2 is on.** They are limp only because they get no signal. Our program does cut their power while it runs at rest (STOP, sitting down), but about 5 to 23 s after it has ended the power comes back by itself. All measured on 23 December 2026, numbers in the table at the end. So plug and unplug servos only with S2 off.

**After Freenove's `servo.py` has run, run `python3 -m crab release`.** Their Ctrl+C lets go of the leg servos only: the head's two (channels 0 and 1) keep their signal, and pull to the middle whenever they next get power. (Read in their code, not tried.)

- [x] **1c. Freenove's code on the Pi, without its installer:** (done on 23 December 2026, their commit b7d228c)
  - In the Pi's home folder. This fetches about 13 MB instead of 193 MB: it leaves out their ready-made Windows and Mac programs.
    ```bash
    git clone --depth 1 --filter=blob:none --sparse https://github.com/Freenove/Freenove_Big_Hexapod_Robot_Kit_for_Raspberry_Pi.git
    ```
    ```bash
    git -C Freenove_Big_Hexapod_Robot_Kit_for_Raspberry_Pi sparse-checkout set Code
    ```
  - **Don't run `Code/setup.py`.** 1d needs nothing from it, and neither does their `servo.py`. It installs system packages and two libraries of theirs, switches SPI on, switches off the camera's automatic detection and writes a fixed camera line instead, all in `/boot/firmware/config.txt`. It keeps one backup, which a second run overwrites. Only their server needs what it installs.
  - If it has to run one day: first `cp /boot/firmware/config.txt ~/config.txt.before-freenove`, and note which camera port is in use (it asks). Then restart, run `python3 -m crab check`, take a test picture, run `python3 -m pytest -q`, and compare the two files.
- [ ] **1d. The ultrasonic sensor,** with Freenove's own program: (wired and working on 23 December 2026; left is the check at distances measured by tape)
  - **Shut the Pi down and unplug it before wiring.** Freenove warns that a mix-up of VCC, Trig, Echo and GND may burn the sensor out ([their wiring picture](https://docs.freenove.com/projects/fnk0052/en/latest/_images/Chapter2_41.png), section 2.5.5 of their tutorial).
  - Go by the names, not by the position: the sensor's pins run Gnd, Echo, Trig, Vcc, and the board's run VCC, TRIG, ECHO, GND. The board's port has two rows. The sensor goes on the outer one, with those four names; the inner row is for I2C and stays empty.
  - Check all four wires once more, then power the Pi. In `Freenove_Big_Hexapod_Robot_Kit_for_Raspberry_Pi/Code/Server`: `python3 ultrasonic.py`. It prints the distance twice a second; Ctrl+C ends it. (`python3 test.py Ultrasonic` does the same a hundred times a second.)
  - Hold a book flat in front of it at 20, 50 and 100 cm, by tape measure. Pass: each within about 3 cm. That limit is ours: Freenove gives none. 300 is the most their program can show, and also what it shows when no echo comes back. On 23 December 2026 that was most of the time while nothing was held in front of it, although something stood about 118 cm away: only now and then did it catch that.
- [ ] **1e. The iPhone on the pretend robot,** left over from step 1b: `python3 -m crab --sim` on the Pi, then `http://<the Pi's name>.local:8080` in Safari.
  - Note the delay shown. Switch to another app for a minute and come back. Add the page to the Home Screen and open it from there.
  - Drive by pad for 3 minutes without touching the phone. Does it lock? Note its Auto-Lock setting.
- [x] **1f. The robot program as a service,** with S2 off and no servo plugged in, so that nothing can move: (done on 23 December 2026)
  - `sudo systemctl start crab-robot`: start, not enable, so that it doesn't start by itself at the next boot.
  - Switch the pad on and hold a stick fully forward, as still as you can, for 10 s. The robot stays "resting". Then `journalctl -u crab-robot -n 40`. Pass: "the pad answers when asked whether it is still there", and no "no news and no answer from the pad".
  - Open `http://<the Pi's name>.local` (no `:8080`) on a phone. Pass: the video shows what the camera sees. Nobody has watched the real camera on a phone before.
  - With the page open, press A once: the page shows only what happens while it is connected. Pass: it refuses to stand, because the servos' supply is off. Write down what the screen says about the cells.
  - `sudo systemctl stop crab-robot`. Pass: `systemctl is-active crab-robot` says "inactive".
- [x] **1g. Freenove's client on a computer.** The calibration (step 5) needs it once the legs are on. The owner chooses and runs one of these: (the first one opened its window on 23 December 2026, on a Mac with an Apple chip and macOS 26.7; the second was not tried)
  - **With Python, on a Mac with an Apple chip:** their `setup_macos.py` can't work there: it pins PyQt5 5.15.2, which exists for Intel Macs only. PyQt5 5.15.11 exists for both. With `uv`, nothing is installed for good. Fetch their code on the Mac with the two commands of 1c. Then in `Code/Client`: `uv run --no-project --python 3.11 --with pyqt5==5.15.11 --with pillow --with numpy --with 'opencv-contrib-python-headless<5' python Main.py`. (It has to be the "contrib" package: their client uses OpenCV's face part as it starts, and the plain one lacks it. Below version 5, because it also uses a face finder that, from memory, version 5 moved.)
  - **Their ready-made `Application/mac/mac`:** 101 MB, not mentioned in their tutorial, and reported to be for Intel Macs (it then needs Apple's Rosetta).
  - Pass for now: its window opens. It can only connect once their server runs on the Pi. The address it starts with is one they ship: put the Pi's own there before you press Connect.
- [ ] **1h. The servos' pair of cells, and steps 2 and 3 with it:**
  - The kit has two separate holders of two cells, each with its own plug. Use one. Two freshly charged cells, each the way round that the holder's print shows. Before its plug goes into the board, measure across the holder, red probe on its plus: 7 to 8.4 V. About 0 V, or a minus sign, means a cell is the wrong way round.
  - **First, without cells: S2 on, and `python3 -m crab check`.** Pass: "servo cells" still reads about 0.1 V while the Pi is on USB. The USB supply then doesn't reach the servos' side.
  - S2 off, the holder's plug into the board, S2 on, `check` again. Pass: "servo cells" reads 7 to 8.4 V, and "Pi cells" is unchanged at about 4 V. Try the socket nearer to S2 first: a guess from Freenove's picture of the board. **If "servo cells" did not change, whatever "Pi cells" does:** S2 off, unplug the holder, and tell the session both readings before you try the other socket.
  - Then steps 2 and 3 below, for this pair only.
  - **Is there power at the servo pins?** Still with no servo plugged in, S2 on, black probe on a black (G) pin and red probe on a red (V) pin of another block, so that they can't touch each other. While `python3 -m crab joint head.pan 0` holds, it must show about 5 V: that proves the probes sit right. Done on 23 December 2026: the table at the end has every state. The pin that switches the power (GPIO4) reads low both with and without power once no program holds it, so only the meter tells.
- [ ] **1i. The first servo: one, loose, with nothing on it.** It waits for the owner's "go", with their hand at S2.
  - **Not passed on 23 December 2026, cause open.** Neither of the two head servos moved, and the board clicked about twice a second. It clicks only with S2 on and a signal on the servo's channel. With Freenove's `servo.py` it was the same: clicking, and the arm stood still. The servo supply stayed at 5.20 V on the meter while it clicked, with the servo plugged in; dips too short for a meter are not ruled out. The servos' cells held 7.8 to 8.1 V, the signal and the plug were right. The Pi's low supply on S1 (below) is a separate open problem until something links the two.
  - **Before a servo gets power again, find out this much, in this order.** S1 stays off throughout. From an architect review the same day:
    1. **No power at all.** The Pi shut down and its USB cable unplugged, S2 off, the servos' cells out, the meter on beep. "Red 7" is the red pin of channel 7; the rows are black for minus, red for plus, yellow for the signal. Red 1 to red 7, and black 1 to black 7. No beep: number 1 is the fault. Then red 7 to one red pin in each leg block: where it doesn't beep, that block may have another supply.
    2. **No servo plugged in.** The Pi on USB again, the servos' cells in, probes on red 7 and on a black pin of block 24 to 26. `release`, S2 on, then on the "go" `python3 -m crab joint head.pan 45`. Listen, and read DC volts, then AC volts. Ctrl+C, S2 off. **It clicks:** the board does it by itself. Stop, film it with sound, and ask Freenove. **It is silent:** the click needs a servo; go on.
    3. **One servo, one change:** the same small servo in a leg block, on channel 16 (`LF.coxa`).
       - S2 off. Move the plug to channel 16, brown on black, orange on yellow. Turn the arm a quarter turn to one side by hand.
       - `python3 -m crab release`. Then the "go", then S2 on, with a hand on it, and `python3 -m crab joint LF.coxa 45`. After 5 seconds at most: Ctrl+C, then S2 off. If it hums, gets hot or jerks: S2 off first.
       - **It moves:** the fault is in block 0 to 7. **It doesn't:** the same once more with one large leg servo, before blaming the board. If every block beeped in the first check, no movement says nothing about the block.
  - **When any servo doesn't move,** the same order saves powered tries: do the pins beep, is the signal there without a servo (about 0.5 V on the yellow pin at 45 degrees), does it click without a servo, does it move in another block, does another type of servo move?
  - The current code is on the Pi (see the notes before step 2 below). Run `python3 -m crab release` once, so that no old signal is left in the servo boards.
  - S2 off. Plug the servo that will turn the head into channel 1 of the port block marked 0 to 7. The board's rows are black for G (minus), red for V (plus) and yellow for S (signal): the plug's brown or black wire goes on black, its orange or yellow one on yellow. Put a servo arm on it, so that you can see it turn, and keep it clear of everything. Turn that arm a quarter turn to one side by hand now, while S2 is off: a servo that is already in the middle has nowhere to go.
  - Log in to the Pi first, then type the command there. **The "go" comes before S2 goes on:** the servo may have power from that moment (1h measures it). Then S2 on, and `python3 -m crab joint head.pan 0`. Pass: it turns to one position, holds it when you push the arm gently, and nothing clicks.
  - Ctrl+C, once. Pass: the arm turns freely.
  - Then `joint head.pan 45` and `joint head.pan -45`. Pass: the same amount to each side, so 0 is the middle of its travel.
  - **If it hums, gets hot, jerks or stops obeying: S2 off at once,** not Ctrl+C. Ctrl+C is right only while everything answers. If the servo boards don't, the program can't tell them to stop their signal, and some seconds after it has ended the servos' power comes back.
  - **S2 off too** if the servo doesn't go limp after Ctrl+C, goes limp and then stiffens again, or the program ends with a Python error (OSError, TimeoutError). Leave S2 off until `python3 -m crab release` has ended with "Servos released."
  - **As soon as a servo moves, measure how finely** (about five minutes, for the calibration design; each command on the "go"). A straw or skewer of about 150 mm on its arm, a ruler behind the tip. `joint head.pan 0`, then `0.5`, `1`, `1.5`, `2`, and back down: does the tip move at every half degree (about 1.3 mm), and does it come back to where it began? Then `joint head.pan -90` and `90`: is the swing 180 degrees?
  - **"Not moving: ..."** is a safety check. Don't get around it: stop, and tell the session what it says.
- [ ] **1j. The head, without the legs, and step 7:**
  - Freenove fits the head after the legs, but it sits on a servo arm at the front of the body, where the legs aren't in the way (judged from their pictures, not tried).
  - **Before you touch the camera's ribbon cable or any plug:** `sudo poweroff`, unplug the USB cable, S2 off. Check that the ribbon is well seated before the Pi starts again.
  - Plug the second head servo, the one that will tilt the head, into channel 0, beside the first on channel 1. S2 is off for that.
  - Each head servo has to be at its middle when its part goes on. Freenove's `servo.py` does that for all servos at once; ours does one at a time: `joint head.tilt 0` while the face goes on, `joint head.pan 0` while the head goes on the body. Each waits for a "go", given before S2 goes on.
  - Then step 7 below. Watch the ribbon and the sensor's wires as the head goes to its ends: if one pulls tight, S2 off, and give it more slack or a smaller `limits` entry.
  - Last, one test picture with the camera in the head.

- [ ] **1k. Hang the bus, and see servo power go off.** The rule that cuts servo power when the I2C bus hangs ([design.md](design.md), "When the I2C bus is in trouble") has only run against a stand-in. Do this before step 9, where the program first holds the robot up. It needs no wire: the Pi pulls its own clock line low for a few seconds, with `bench/hang_bus.py`. Not run yet (23 December 2026): the Pi was in use for the first servos.
  - **Copy the code to the Pi first,** with the robot program stopped: `bash code/deploy.sh <user>@<the Pi's name>.local`, from a checkout that has both the stop rule and the power lock (olinesn/crab-robot#28 and olinesn/crab-robot#29). `bench/hang_bus.py` came with the first. Without the second, servo power comes back by itself in the part with S2 on.
  - **First with S2 off.** No servo gets a signal. In `~/crab-robot`, with the robot program stopped:
    ```bash
    python3 bench/hang_bus.py measure
    ```
    ```bash
    python3 bench/hang_bus.py measure --old
    ```
    Pass: the first says that servo power went off within 0.5 s, and that a failed message took about 20 to 50 ms. The second uses Linux's own time-out, so there a message takes about 1 s. Keep the line of numbers that each prints.
  - **Then with S2 on and no servo plugged in,** on the owner's "go". The multimeter on a red (V) and a black (G) pin of two servo blocks, as in 1h. `python3 -m crab release` first, then S2 on, then `python3 -m crab joint head.pan 0`: about 5 V. In a second terminal: `python3 bench/hang_bus.py hold 60`. Pass: 0 V at once, and the first terminal says why it stopped and that servo power stays off. **Watch the meter for a full minute after that:** without the lock, power comes back 5 to 23 s after a program has ended. Pass: 0 V all the time, and `pinctrl get 4` says `op dh`.
  - **If the power does come back, S2 off at once:** the servo board still sends the old position. Tell the session.
  - Then clear the lock: S2 off, `python3 -m crab release`, wait for "Servos released.", S2 on. Pass: about half a minute later the meter shows about 5 V again, as after any normal end.
  - **Once a loose servo moves (1i), the same with that servo,** with a hand at S2. Pass: within half a second its arm turns freely, and it stays free for a minute.
  - If the script was killed while it held the line: `python3 bench/hang_bus.py let-go`.

**From S1 the Pi's supply was too low during its first minute; at rest it is not measured.** Tried once, on 23 December 2026, with the USB cable out, both pairs of cells in and S2 off: 4.42 to 4.43 V where it had 5.16 V on USB, and `vcgencmd get_throttled` gave `0x50005` (too low now, and before). The Pi was still busy starting. Its cells held about 8.1 V meanwhile (worked out from the reading, not measured with a meter). **Until this is measured, run the Pi from USB only.** To measure it, in this order:
1. Shut the Pi down. Unplug the USB cable and lay it out of reach. S1 and S2 off.
2. Put a jumper wire on the pin marked 5V in the inner row of the port that the ultrasonic sensor uses. Its free end must touch nothing. (Don't probe that port itself with power on: the next pin goes straight to the Pi.)
3. The Pi's pair of cells into its holder, each the way round that the print shows: 7 to 8.4 V across the holder. Then its plug into the board.
4. S1 on. Measure between the wire's free end and a black pin of any servo block: during the start, and after 3 minutes at rest.
5. After 10 minutes: `vcgencmd get_throttled` on the Pi. `0x0` is the pass. `0x50000` means that it was too low earlier, since the start, but not now; `0x50005` means that it is too low now.
6. `sudo poweroff`, and measure once more when the Pi's light is red.
7. S1 off, the jumper wire off, the Pi's cells out. **Only then the USB cable back in.**

Near 5 V when the Pi is off but about 4.4 V when it runs: that path can't carry the Pi. About 4.4 V even when it is off: it is set low or faulty. Freenove gives no limit for the board's 5 V.

**What the board's lights say:** the one next to S2 shows whether S2 is on. The one next to S1 is lit by the USB supply too, so with the cable in it doesn't show S1.

## On the Pi: robot on a box, feet in the air

The kit is built, tested and calibrated with Freenove's tutorial. `setup_pi.sh` has run (step 1b). The robot program is not switched on yet, so the bench commands have the boards to themselves. If you did switch it on, stop it first: `sudo systemctl stop crab-robot`.

**Before step 4, the first one that gives a servo power:**

- **Put the current code on the Pi.** Merging a pull request doesn't do that: `bash code/deploy.sh <user>@<the Pi's name>.local` does. The owner chose on 22 December 2026 to have every open fix on it: merge the branches of all open pull requests in a throwaway copy, run the tests there, and copy from it. **Then run `bash setup_pi.sh` on the Pi again and restart it:** copying doesn't do that, and the script also makes the Pi notice a lost ssh connection. Run the tests there last. On 22 December 2026 all of this was done with `main` at 018434d. Copy again only when there is something newer: a change on `main`, or a fix in an open pull request.
- **If the Wi-Fi or ssh goes while a servo has power, use switch S2 at once.** With the setup script run and the Pi restarted, the servos let go by themselves after about 16 s. Without that they can stay powered for 2 hours or more. Measured on the Pi on 22 December 2026, with a stand-in for the robot's board and a frozen connection (the Wi-Fi stayed on): `pose stand` let go after about 13 s, both times. Once you can log in again, run `python3 -m crab release`.
- **Run `pose` and `joint` from a terminal on the Pi:** log in with ssh first, then type the command there. A command sent as `ssh <the Pi> '<command>'` has no terminal, so losing the connection doesn't end it.
- **Press Ctrl+C once only.**
- **Run `python3 -m crab release` before S2 goes on, and never switch S2 on while something holds a pose.** After an emergency S2-off, end the program first. The program can't see S2, so the servos would all jump at once ("Before switch S2 goes on", above).

- [ ] **2. What is connected:**
  - `python3 -m crab check`. It moves nothing.
  - Pass: both servo boards and the battery reader "found"; I2C speed 400 kHz; the camera named; the pad listed if it is paired and on, with "answers when asked" under it.
  - Note which connection board the kit has, V1.0 or V2.0 (Freenove's README shows a picture of each). It is the small black board that joins the Pi to the big one: V1.0 has 8 pairs of holes for the Pi's pins, V2.0 has 10, counted on their pictures. Their code treats both the same for the servos, the cells, servo power and the buzzer. Only the LED strip differs, and this program doesn't use it.
- [ ] **3. Which battery reading is which:**
  - `check` shows both pairs, each 7 to 8.4 V on charged cells.
  - Unplug the servo pair's holder, with S2 off, and run it again. Pass: "servo cells" now reads "absent", "Pi cells" is unchanged. **Switching S2 off is no test:** on this board "servo cells" stays the same, because the reader sits ahead of the switch (23 December 2026: 7.9 V throughout, with S2 off for about 15 s and its light out).
  - If the wrong one dropped, swap `servo_adc_channel` and `pi_adc_channel` under `[battery]` in `local.toml`.
  - With a multimeter: if a reading is off by more than 0.2 V, scale `adc_volts_per_count` under `[hardware]`.
- [ ] **4. Assembly pose:**
  - `python3 -m crab pose assembly`
  - Pass: every leg straight out and level with the knee bent slightly down, head straight ahead: the pose the legs were fitted in. Ctrl+C lets every servo go limp.
  - "Not moving: can't read the cells' voltage": step 3 has to pass first. "Can't read the cells' voltage any more" or "The servo cells are flat" while it holds: support the robot and press Ctrl+C, then find out why, or charge them.
  - A leg that points elsewhere: its horn is on a different notch than Freenove's `servo.py` pose, or a servo is on the wrong channel.
- [ ] **5. Calibration:**
  - **Do the measuring of step 6 first.** It needs no power, and reading this step's result needs that number ([calibration.md](calibration.md), finding 1).
  - `python3 -m crab import-calibration <Freenove's folder>/Code/Server/point.txt`
  - Stand the robot on the kit's printed calibration sheet, then `python3 -m crab pose calibration`.
  - Pass: every foot tip sits on its mark, as it did in Freenove's client. A foot up to about 3 mm beside its mark can come from rounding alone: their server rounds every joint to a whole degree and this program doesn't. Write down how far each tip is from the middle of its mark.
- [ ] **6. Rest height:**
  - Lay the robot on the floor on its belly, servos limp. Measure from the floor up to the axis of a leg's lift servo (the second servo out from the body). Measure both middle legs and one front leg: they should agree within 1 mm. Write the average down.
  - **What goes in `local.toml` depends on step 5** ([calibration.md](calibration.md), finding 1). Look at the six lines of Freenove's `point.txt`:
    - **All six read 140, 0, 0:** that is the file as it ships. The calibration was not saved, or this is the wrong copy (their server and their client each keep one). Stop, find the saved one, and do step 5 again with it: until then `calibration.json` holds the unsaved one.
    - **Otherwise, take the average of the six third numbers.** They can differ from leg to leg by 15 mm (the one example in Freenove's tutorial does), so go by the average.
    - **The average is nearer to minus the height you measured than to 0:** the hips' height is already inside the calibration. Set `rest_height_mm = 0` under `[stance]`. With the measured height there it would be counted twice, and the legs would push the body up by that much as they wake.
    - **The average is nearer to 0:** the feet were left level with the hips, not lowered onto the paper. Set `rest_height_mm` to the measured height, and tell the session before step 10: finding 1 then doesn't hold for this robot.
  - Set one or the other: the robot file's 20 mm is a guess, and fits neither.
- [ ] **7. Head directions:**
  - `python3 -m crab joint head.pan 30`. Pass: the head looks to the robot's own left.
  - `python3 -m crab joint head.tilt 30`. Pass: it looks up.
  - Wrong way: set `sign = -1` under `[head.pan]` or `[head.tilt]` in `local.toml`.
  - Then try the ends: `head.pan 90`, `head.pan -90`, `head.tilt 90`, `head.tilt -40`. A servo that strains or buzzes against a stop needs a smaller `limits` entry.
- [ ] **8. Leg directions**, on one right leg and one left leg:
  - `joint RF.coxa 20`: the foot swings towards the front. `joint LF.coxa 20`: towards the back. (Both are anticlockwise seen from above.)
  - `joint RF.femur 20` and `joint LF.femur 20`: the leg lifts.
  - `joint RF.tibia 60` and `joint LF.tibia 60`: the shin folds down, 60° from straight.
  - These follow from a hand copy of the kit's formulas, made for this program's tests. A failure here means that copy is wrong or this robot differs from the kit: tell the session which joint, and which way it moved.
- [ ] **9. Letting go:**
  - `python3 -m crab pose stand`, then Ctrl+C. Pass: every servo limp at once.
  - Switch the robot program on: `sudo systemctl enable --now crab-robot`. From here on it starts at every boot, and `deploy.sh` leaves it running on the old code until you restart it: with the robot resting, `bash code/deploy.sh --restart <user>@<the Pi's name>.local` on your computer. Open the app at `http://<the Pi's name>.local` (no `:8080` now, same PIN).
  - Stand it up from the app, then `sudo systemctl stop crab-robot`. Pass: the legs lower, then go limp.
  - `sudo systemctl start crab-robot`, stand it up again, then `sudo systemctl kill -s KILL crab-robot`. Pass: limp within about a second, and the app is back within ten.
  - After each, push a leg gently. Note whether it is fully free or still powered (open question 7).
- [ ] **10. First stand, feet still in the air:**
  - Program running, app open. Press Stand up.
  - Pass: the legs wake one after another, opposite corners first, then all push down to the standing pose together.
  - Push the walk stick a little: the legs step in the air. Try all three gaits at speed 1, sideways, and turning.
  - STOP: everything limp.
  - **A lost pad, before the robot is on the floor.** Switch the pad off and on again, stand the robot up with A, and keep rolling the left stick in circles, so that the legs step in the air. Then pull the pad's batteries out. Pass: the legs stand still within about 2 s. `journalctl -u crab-robot -n 30` says "the pad answers when asked" for each time it connected. It is the first time the pad is asked by the program as a service: if the legs step on for 3 s or more, stay off the floor and tell the session.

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
- [ ] **12. Pad lost** (it is asked whether it is still there), with the pad paired to the Pi. Step 1b did this on the pretend robot; now the real one walks:
  - Hold the left stick fully forward, as still as you can, for 30 s. Pass: the walk never hesitates, and the log has no "no news and no answer from the pad" line.
  - While walking, keep rolling the stick in circles and pull the pad's batteries out. Pass: the robot stands still within about 2 s. Note the time. Also try it by walking away with the pad until it is out of range. Come back with the stick still held. Pass: the robot stays still until you let go once, and the next push drives. The log says "ignored until it is let go", then "they drive again".
  - While walking with the stick held, switch the pad off (hold the Xbox button about 6 s). Pass: it stops at once when the pad's light goes out.
  - Skip this with the pad paired to a phone: the owner chose on 22 December 2026 to pair it only to the robot. A page can't ask the pad, so the walk would probably stutter when the stick is held very still (not measured).
  - Hesitations with the pad paired to the Pi, or no stop → tell the session, with the last lines of the log.
- [ ] **13. Losing the driver:**
  - Walk with a touch stick held, then lock the phone. Pass: stops at once.
  - Walk again from a laptop's browser with W held, then switch the laptop's Wi-Fi off with the mouse. Pass: stops within about half a second.
  - Leave it standing, untouched. Pass: it sits down after 2 minutes.
- [ ] **14. Both phones** (iPhone and Android):
  - The page opens at `http://<the Pi's name>.local`, the video shows what the camera sees, and the first chip reads "connected" with a delay under about 50 ms.
  - Switch to another app for a minute and come back. Pass: "connected" again within a few seconds, without touching anything.
  - Add it to the Home Screen and open it from there.
- [ ] **15. Cells:**
  - Walk until the low-cells warning (6.8 V) and note the minutes. Stop there and charge.
  - To see the stop rule without draining cells: under `[battery]` in `local.toml`, set `stop_v` to 0.2 V above the "servos" reading on screen, then, with the robot resting, `sudo systemctl restart crab-robot`. Pass: the screen says the cells are flat, it refuses to stand, and the buzzer sounds every 2 seconds. Remove the line afterwards and restart again.
  - To see what a lost reading does: under `[hardware]` in `local.toml`, set `adc_address = 0x49`, where no chip answers, then, with the robot resting, `sudo systemctl restart crab-robot`. Pass: within about 3 seconds the screen says it can't read the cells' voltage, the buzzer beeps, and it refuses to stand. Remove the line afterwards and restart again. (Sitting down after 10 seconds without a reading can't be tried this way: only a simulated robot has done it.)
- [ ] **16. Heat, after 10 minutes of walking:**
  - Touch the lift and knee servos: warm is fine, too hot to hold means shorter runs or a lower stance.
  - `vcgencmd measure_temp`: well under 80 °C, where a Pi 5 starts to slow itself down.

## Numbers to bring back

| Step | What | Value |
|---|---|---|
| 1b | The last line of `python3 -m pytest -q` on the Pi (passed, skipped, failed, seconds) | 492 passed, 10 skipped, none failed, 66.82 s (`main` at 018434d) |
| 1b | Did the pad pair with the Pi and stay connected? | Yes, on the second try: the first said connected, but `check` didn't list the pad ([software.md](software.md) says what to do). Then no drop in 40 minutes, except when its batteries were pulled or it was switched off. |
| 1b | Seconds to stop after the pad is switched off; any hesitation in 30 s of steady stick? | Switched off: Linux noticed at once. Batteries pulled out: standing still after 1.95 s. Hesitation: yes at first (it walked for only 28% of a 37 s push). None since the program asks the pad: 175 s of driving without a break, and later a 40.6 s push. The pad said nothing for 38.3 s of that push, and the walk never slowed (159.1 mm/s in all 390 state messages, counted from 1.5 s after the push began). Walked out of range with the stick rolling: standing still 1.9 s after the pad's last word, while Linux took 7.6 s to notice. Back in range with the stick held, the walk went on within about 0.1 s. Since olinesn/crab-robot#23 it waits, tried the same evening: the pad was lost and back for 0.2 s, then lost for good and back after 18 s with the stick rolling. It stood still for all 59 s, and walked on the first push after the stick was let go for half a second. |
| 1b | Delay shown on each phone (ms); reconnect after switching apps? | Galaxy Z Fold 7 with Brave: 5 to 14 ms; reconnects by itself, also after the screen went dark. iPhone: not tried yet. |
| 1b | Does the phone lock while you drive by pad? | Yes: the Galaxy dimmed, then went dark after about 3 minutes. Set its screen timeout to 10 minutes. |
| 1b | The Pi's supply: `vcgencmd get_throttled`, and the volts | Official 5 A USB supply, 23 December 2026: `0x0` 3 and 37 minutes after a start, 5.16 and 5.15 V. From S1, in the first minute after a start: `0x50005`, 4.42 to 4.43 V. |
| 1d | Ultrasonic sensor: shown at 20, 50 and 100 cm | 16.8, 47.9 and 90.1 cm on average, with the book held at those distances by eye, so this says nothing about its accuracy yet. An echo at every reading for 37 s, two a second. By tape: not tried yet. |
| 1e | iPhone: delay (ms), back after another app, Home Screen, does it lock? | |
| 1f | As a service: does the pad answer? What does the screen say about the cells? Video on a phone? | The pad answers. A stick held forward for at least 9.8 s, with no news from the pad, kept control the whole time. The screen says "servos off" and "Pi: no cells" (0.1 and 4.1 V), and A is refused. The Galaxy shows the real camera, with 11 ms delay; the picture is a quarter turn round, with the camera lying loose, and its dark parts look blue. |
| 1g | Freenove's client: which way, and does its window open? | With Python through `uv`, on a Mac with an Apple chip: its window opens. Not connected to anything yet. |
| 1h | Servo cells with S2 on and no cells in; volts at a free servo port (a) after a restart, (b) after `release` | 0.1 V with S2 on and no cells, so USB doesn't reach the servos' side. Volts at a servo port, S2 on, no servo plugged in: 5.20 V right after a restart, before any program; 5.20 V while `joint` holds; 0 V while the program runs at rest; 0 V about 5 s after a program ended; 5.20 V again within 23 s of its end, and still 6 minutes after. |
| 1i | First servo: holds, limp after Ctrl+C, same amount to each side? | No movement, with either head servo, and clicking from the board; 5.20 V on the meter while it clicked. The second servo didn't move with Freenove's `servo.py` either. Cause open. |
| 1i | Loose servo: moves at every half degree? Comes back to within how many mm? Swing in degrees? | |
| 1k | Bus hung: seconds until servo power is off; how long a message takes to fail (20 ms time-out, and Linux's own); volts at a servo port a minute after the program ended | |
| 2 | Connection board V1.0 or V2.0 | |
| 3 | Battery channels as in the robot file, or swapped? | The servo pair is as in the robot file: 0.1 V without its cells, 7.94 V with them, where the multimeter gave 8.11 V before they went in (0.17 V low, inside the 0.2 V limit). S2 makes no difference to it. The Pi's pair is as in the robot file too: 4.1 V without its cells, 9.1 V with them on S1. **That 9.1 V is wrong** (multimeter: 8.18 V): the reader measures against the board's own 5 V, so when that sags, the cells look fuller than they are. |
| 6 | Hip height when lying, on three legs (mm); the six third numbers of `point.txt`; what `rest_height_mm` was set to | |
| 7 | Head pan and tilt: sign as guessed, or flipped? | |
| 9 | Legs free or still powered after the program exits? | |
| 11 | Seconds per metre at speeds 1, 2, 3 | |
| 11 | Scuffing? Legs keep up at speed 3? | |
| 11 | Lowest servo voltage while walking | |
| 12 | Seconds to stop after the pad is switched off (on the Pi / on the phone) | |
| 12 | Any hesitation in 30 s of steady stick? | |
| 14 | Delay shown on each phone (ms); reconnect after switching apps? | |
| 15 | Minutes of walking to the low-cells warning | |
