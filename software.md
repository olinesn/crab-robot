# Software: the Pi walks, the pad and the phone ask

## What runs where

**Pi: `python3 -m crab`** ([code/crab/](code/crab/)). One program. It needs no packages beyond the ones `setup_pi.sh` installs with apt.

| File | What it does |
|---|---|
| `model.py` | reads the robot file, then this robot's own `local.toml` and `calibration.json` |
| `kinematics.py` | foot position ↔ joint angles for one leg |
| `gait.py` | the walk: where every foot should be, 50 times a second |
| `controller.py` | the 50 Hz loop: stand, sit, walk, head, batteries, every stop rule |
| `intent.py` | the "what the driver wants" message, and who is driving when several devices are connected |
| `gamepad.py` | reads an Xbox pad paired to the Pi |
| `padlink.py` | asks that pad whether it is still there, while a stick is held and it says nothing |
| `server.py` | web server: the app's files, the WebSocket, the video, the PIN |
| `camera.py` | Pi camera → JPEG stream. The camera runs only while someone is watching |
| `hardware/pi.py` | the kit's board: servo drivers, battery reader, servo power switch, buzzer |
| `hardware/sensors.py` | a slot for each of the robot's own sensors, and the rule that leaves one in trouble alone ([sensors.md](sensors.md)) |
| `hardware/mpu.py` | the motion sensor: asks the chip whether it is an MPU-6500 or an MPU-6050, sets it up, reads it once per update, and turns its axes into the body's. **So far run only against stand-ins,** and on one reading from this robot's chip |
| `hardware/ranger.py` | the ultrasonic sensor on the head: a ping every fifth update, and the echo's length from the times the kernel noted. It never waits for an echo. Not yet tried on the real sensor |
| `hardware/sim.py` | a pretend body, for running everything with no robot |
| `watchdog.py` | tells systemd the loop is alive |
| `../bench/mpu_bench.py` | not part of the program: the motion sensor's bench checks, which also find how the chip sits and make its recording |
| `../bench/hang_bus.py` | not part of the program: hangs the real bus for a few seconds, for bench step 1k |
| `../bench/ranger_bench.py` | not part of the program: the ultrasonic sensor's bench checks, which also make its recording. It does nothing until two multimeter readings are safe |
| `__main__.py` | the command line: run, and the bench commands |

**Phone: [code/web/](code/web/)**, served by the Pi. `app.js` keeps the connection and draws the screen; `intent.js` turns thumbs, keys and a pad into the intent; plus `index.html` and `style.css`. No build step, no outside packages.

**The robot itself: [code/config/freenove_big_hexapod.toml](code/config/freenove_big_hexapod.toml).** Sizes, joint order, servo channels, limits, gaits, battery thresholds and safety times, each with a comment.

## The messages

JSON text over one WebSocket at `/ws`. **Any program that speaks these can drive the robot**, which is how a Steam controller or a VR page will plug in later.

| Direction | Message | When |
|---|---|---|
| to the robot | `{"t":"intent","forward":0.6,"left":0,"turn":0,"pan":0,"tilt":0}` | 20 times a second while anything is held, and once when it is let go. Each value is −1 to 1. Optional `pan_to` / `tilt_to` (radians) aim the head at a fixed angle |
| to the robot | `{"t":"cmd","name":"speed","value":"up"}` | a button. Names: `stand`, `sit`, `toggle`, `stop`, `speed` (up, down or 1–3), `height` (up, down or mm), `gait` (next or a name), `camera_mode` (toggle, true or false), `center`, `beep` |
| to the robot | `{"t":"ping","id":7}` | once a second; answered with `pong`, which gives the delay shown on screen |
| from the robot | `{"t":"hello","you":"app-1","robot":{…}}` | once: this screen's name, the robot's name, where its legs are, its gaits |
| from the robot | `{"t":"state", …}` | 10 times a second: mode, who is driving, speed, gait, how fast it is really walking, head angles, every foot, cells (and whether they can't be read), fault, recent events, pad, camera, and `sense`: what the sensors say |

**`sense`** looks like `{"tilt":[2.1,-0.8],"range":["ok",43.2]}`. It is for the screen only: nothing in the program acts on it.

| Part | Means |
|---|---|
| `"tilt":[2.1,-0.8]` | nose 2.1° down, left side 0.8° down (+ is nose down, + is right side down), averaged over half a second |
| `"range":["ok",43.2]` | the nearest thing heard in the last second is 43.2 cm from the head |
| `"range":["no_echo",300]` | nothing within 300 cm was heard in the last second. That is not the same as "clear" |
| `null` for a part | that sensor is switched on but gives no usable reading |
| a part left out | that sensor is switched off. With both off, `sense` itself is `null` |

The video is `/video.mjpg`. `/api/info` and `/api/login` handle the PIN.

## Run it

**With no robot**, on any computer with Python 3.11 or later. Everything runs: the walk, the page, the video (a drawn test card that pans with the head).
From the repository's folder:
```bash
cd code
uv run --no-project --with aiohttp --with pillow python -m crab --sim
```
- Open <http://localhost:8080>. The keyboard works: Space stands, W A S D walks.
- From a phone on the same Wi-Fi: `http://<this computer's name>.local:8080`.
- `--sim-volts 6.7` shows the low-cells warning, `6.3` the flat-cells stop. `--pin 2468` makes it ask for a PIN.
- `--sim-tilt 3,-2` and `--sim-range 43` show the tilt and distance lines: nose 3° down and left side 2° down, something 43 cm ahead. Write `--sim-tilt=-3,2` when it starts with a minus. `--sim-range 400` gives "no echo".
- **On the Pi,** `--sim --real-sensors --real-camera` is a pretend body with the board's own sensors and the real camera. It touches no servo board and no servo power pin. The sensors have to be switched on in `local.toml` (below). Without `--sim` these four flags are refused, so that forgetting it can't start the robot.

**On the Pi** (Raspberry Pi OS 64-bit). Steps 1–3 need only the Pi, so do them before the kit is built:
1. Copy the code to the Pi, from your computer. It lands in `~/crab-robot` there:
```bash
bash code/deploy.sh <user>@<the Pi's name>.local
```
2. On the Pi, in that folder: `bash setup_pi.sh`, then reboot. It ends by showing the PIN the phone app will ask for.
3. Do step 1b of [bench-test.md](bench-test.md): the pad and the phones against a pretend robot.
4. Build the kit with Freenove's tutorial, including its own tests and its calibration. Their `servo.py` holds the servos in place while the legs go on.
5. Go through the rest of [bench-test.md](bench-test.md). Its step 9 switches the robot program on, and from then on it starts at boot.
6. On the phone, on the same Wi-Fi: `http://<the Pi's name>.local`. It asks for the PIN once. "Add to Home Screen" gives it an icon.

- **`deploy.sh` is also how every later change reaches the Pi.** It never touches the robot's own `local.toml` and `calibration.json`. It needs rsync on both ends (setup installs it; before that, `sudo apt install rsync` on the Pi if the first copy complains).
- **`deploy.sh` never restarts the program by itself.** A restart makes a standing robot sit down and go limp. Until the program restarts it runs the old code, while the phone's page is already the new one. Once the app says "resting", restart it by adding `--restart`:
```bash
bash code/deploy.sh --restart <user>@<the Pi's name>.local
```
- **`--restart` asks for your password on the Pi,** so run it in a terminal of your own: a Claude session has none to type it in.
- **`--restart` only restarts a program that is running.** One that you stopped for a bench command stays stopped, and uses the new code when you start it again.
- **Never run Freenove's server at the same time:** both would drive the same servo boards.
- Log: `journalctl -u crab-robot -f`. It prints the address of the app when it starts.
- Bench commands need the boards to themselves, so stop the program first:
```bash
sudo systemctl stop crab-robot
```

| Command | What it does |
|---|---|
| `python3 -m crab check` | looks for the chips, cells, camera and pad, tries each sensor that is switched on, and asks a Bluetooth pad whether it answers. Moves nothing |
| `python3 -m crab sense` | prints what the switched-on sensors say, twice a second. `--seconds 60` ends it by itself. `--record` keeps every reading in a file, with the notes you type while it runs. Moves nothing |
| `python3 -m crab sense --board-traffic --seconds 120` | for the bench, with the robot program stopped and switch S2 off: also sends both servo boards "no signal" in every update, and counts what fails. It won't start while a board gives any servo a position |
| `python3 -m crab release` | servos limp and unpowered, now |
| `python3 -m crab pose assembly` | holds the pose the servo horns were fitted in |
| `python3 -m crab pose calibration` | puts every foot on its mark of the kit's calibration sheet |
| `python3 -m crab pose stand` | stands still at walking height |
| `python3 -m crab joint RF.femur 20` | holds one joint at an angle; every other servo stays limp |
| `python3 -m crab import-calibration point.txt` | takes over the calibration made with Freenove's client |
| `python3 -m crab pin` | shows the app's PIN, and makes one if the robot has none |

Add `--sim` to `pose` or `joint` to print the servo angles without sending them.

`pose` and `joint` don't move when the servo cells are flat or can't be read. If the cells run low or flat while they hold, or can't be read any more, they print it and keep holding, because letting go could drop the robot. They don't beep, so look at the screen now and then.

### Settings for this one robot

Put them in `local.toml` in the program's folder on the Pi (`~/crab-robot`). It has the same layout as the robot file, holds only what differs, and stays out of git. `deploy.sh` never copies or changes it.
```toml
[server]
pin = "271828"         # made by setup; change it here. pin = "" means no PIN: anyone on the Wi-Fi can drive

[head.pan]
sign = -1              # if the head turns the wrong way (bench step 7)

[stance]
rest_height_mm = 0     # 0 with a calibration made on the sheet; bench step 6 says when

[sensors.imu]
enabled = true         # the tilt on the screen. [sensors.range] is the distance ahead

[control]
time_loop = true       # the log then says once a minute how long the 50 Hz loop's updates take
```
A phone asks for the PIN once and then remembers it, also after the robot restarts. Changing the PIN makes every phone ask again.

### No shared Wi-Fi

The phone reaches the robot only on a network that lets devices talk to each other. Home Wi-Fi does. Campus, office and guest networks often don't.

- **A pad paired to the Pi needs no network.** The robot drives with no phone at all; you only go without the video and the screen.
- **Check early:** bench step 1b opens the page from the phone, on the network the robot will use.
- **Several access points with one name:** on 23 December 2026, on a window sill, the Pi hopped between two or three of them several times in half an hour, and was unreachable for about 30 s each time. A command run over ssh then ended by itself after 13 s and let go of its servo, as it should. Keep the robot well inside the reach of one.
- **If the page won't open there,** the fix is for the Pi to make its own Wi-Fi hotspot that the phone joins. That is not set up or tested yet.

## Pair the Xbox pad

**Update the pad's firmware first** (Xbox Accessories app on a Windows PC, or an Xbox). Old firmware lays its buttons out differently and has known Bluetooth troubles.

**With the Pi** (drives with no phone and no Wi-Fi). Hold the pad's pair button until the light flashes fast, then on the Pi:
```
sudo bluetoothctl
scan on            # wait for "Xbox Wireless Controller", note its address
scan off
pair <address>
trust <address>
connect <address>  # usually not needed
```
- From then on, tap the Xbox button to reconnect. Don't press the pair button again: it wipes the pad's key.
- If it says connected but `check` doesn't list it, Linux got a broken description of the pad (`journalctl -k` then says "unbalanced collection"). `remove <address>`, press the pad's pair button again and pair once more, with `scan off` before `pair`. This happened on the first try with a real pad, and the second pairing worked.
- If it says connected but keeps blinking and drops after a couple of minutes, set `Privacy = device` and `JustWorksRepairing = confirm` under `[General]` in `/etc/bluetooth/main.conf`, restart Bluetooth, `remove <address>` and pair again.
- `python3 -m crab check` lists the pad once it is connected. The program finds it by itself, whenever it connects.
- The phone is then only a screen. If it locks, the video stops and the robot keeps driving.
- Linux gives the pad one of two stick layouts, depending on the driver. The program tells them apart by itself.

**Or with the phone**, in the phone's Bluetooth settings. Then open the page and press any button: a browser shows a pad to a page only after a press. That first press does nothing to the robot, except B, which always stops it.
- **Set the phone's auto-lock to several minutes first.** With the pad in your hands nothing touches the screen, so the phone locks on its timer. The page then lets go of the sticks, and the robot stops.
- A page may keep the screen on only when it is served over https. `--cert` and `--key` do that ([design.md](design.md)); it is not set up yet.

## Tests

From the repository's folder:
```bash
cd code
uv run --no-project --with pytest --with aiohttp --with pillow --with hypothesis python -m pytest -q
```
That also runs the phone app's own tests (`node --test tests/js/`) when Node.js is installed. Nothing in them needs a robot, and time is a number the tests move forward themselves, so the whole suite takes under a minute.

The files `tests/test_*_properties.py` state rules that must hold whatever the driver does, and Hypothesis makes up drives and messages to try them on: the same ones every time, unless `HYPOTHESIS_PROFILE=explore` asks for many new ones. Without Hypothesis these files are skipped.

The tests never read or change a robot's own `local.toml` and `calibration.json`, so they also run on the Pi: `python3 -m pytest -q` in `~/crab-robot` (bench step 1b). To try them that way on this computer, in a copy made by `deploy.sh` with settings of its own next to it:
```bash
uv run --no-project --with pytest --with aiohttp --with pillow --with hypothesis bash tests/as_on_the_robot.sh
```
CI runs that script on Debian Bookworm and Trixie too.

| Tests | What they check |
|---|---|
| `test_kinematics.py`, `test_stock.py` | the leg maths, and that the servo angles sent are the ones the kit's formulas give, as copied out by hand for these tests |
| `test_gait.py` | as a floor would: feet on the ground never slide, enough feet are down, the body's middle stays over them, no joint is asked for more than it can do |
| `test_controller.py`, `test_intent.py` | standing, sitting, driving, every stop rule, batteries, faults |
| `test_hardware_pi.py` | the board driver against stand-ins that behave like the real chips, register by register |
| `test_stop_in_time.py`, `test_stop_in_time_properties.py` | that servo power goes off in time when the I2C bus hangs or a board falls silent, in every mode and in `pose` and `joint`, whenever it starts; and that trouble that passes doesn't drop the robot |
| `test_power_stays_off.py` | that no servo pulls after the program has ended with a board it could not reach, and that a normal end leaves servo power as it was |
| `test_ranger.py`, `test_ranger_properties.py` | the ultrasonic sensor's driver against a stand-in for the sensor and for the GPIO library: distances, "no echo", a wire off, an echo line that hangs, when it pings, and which pins it never touches |
| `test_sensors.py`, `test_sensors_properties.py`, `test_sensors_on_a_sick_bus.py`, `test_sense.py` | with stand-in sensors: whatever a sensor does, the servos are sent the same angles; when one is left alone and for how long; that servo power still goes off in time; the `sense` entry; the loop's timing of itself; the `sense` and `check` commands |
| `test_mpu.py` | the motion sensor's driver against stand-ins for both chips, register by register: ranges, filters, temperature, every way the chip can sit, a chip that resets itself or is stuck; `check` and `sense --board-traffic`; one real reading |
| `test_bench_mpu.py` | the motion sensor's bench script: that each of its checks fails when it should, on what the program itself prints and logs. The whole script in real time, by hand before a bench visit: `try_mpu_bench.py` |
| `test_bench_hang_bus.py` | the script that hangs the robot's real bus (bench step 1k): that it lets go of the line however it ends |
| `test_bench_ranger.py` | the ultrasonic sensor's bench script: which multimeter readings it calls safe, that it pings nothing before them, and that its recording can be put through the driver again |
| `test_gamepad.py`, `test_padlink.py`, `test_camera.py`, `test_server.py` | the pad reader (with 37 s recorded from a real pad), asking a pad whether it is still there, the camera, and the server over real HTTP and WebSocket on this computer |
| `test_model.py`, `test_cli.py`, `test_pi_files.py` | the robot file, the command line (including one run of the whole program), the Pi setup files, and the update script: copying to a folder on this computer, and to a pretend Pi whose program it must not restart unasked |
| `tests/js/`, `test_app_js.py` | the phone app in a stand-in browser, and the app against the robot's real messages in both directions |

## Tested here, and not yet

**Tested here** (a Mac, simulated robot, 22 December 2026):
- 330 Python tests pass on Python 3.11, 3.13 and 3.14, and 48 app tests on Node 26.
- The servo angles match a hand copy of the kit's formulas to within 0.0001°, and to within 0.002° with a calibration loaded, over 120 foot positions. (The kit's code then rounds to whole degrees; this doesn't.) The copy itself is unchecked until bench steps 4, 5 and 8.
- In all three gaits at all three speeds, and with the sticks thrown about at random: no foot on the floor slides, and no joint leaves its limits.
- The whole program, started as a real process with `--sim`: stands, walks, streams video, and sits down when told to stop.
- The page in a real browser at phone size against the simulated robot: stand, walk and aim the head by keys and by the on-screen sticks (with a mouse and with made-up finger events, not a real finger), STOP, help, PIN, low-cells warning, the warning and sitting down when the cells can't be read, upright and sideways.
- **On the robot's own Pi** (Pi 5 with 8 GB, Raspberry Pi OS 64-bit, Trixie, 22 December 2026): `deploy.sh` copied `main` at 018434d, `setup_pi.sh` was run again without errors and the Pi restarted, and then the tests gave 492 passed, 10 skipped in 67 seconds. `check` found the servo boards, the battery reader, the motion sensor and the camera, and the pad answered it.
- A pad means the same on the phone as on the robot: the same stick positions give the same intent through both paths.

**Not tested yet:**
- **Anything that moves the robot.** On the Pi only `check` has used the board, and it only reads. The servos, the servo power switch and the buzzer have never been used. The camera gives pictures through the program's own code (640 × 480, 20 a second, the first about 0.6 s after it is switched on), but nobody has watched them on a phone yet.
- **A real Xbox pad through a phone.** On the Pi, a real one (model 1914, firmware 5.09) drives the pretend robot.
- **An iPhone.** A Galaxy Z Fold 7 with Brave has run the page against the pretend robot.
- **The stop rule for a hung I2C bus,** on the real bus (bench step 1k).
- **The robot program as a service, and `deploy.sh --restart`.** The service is installed on the Pi but has not been switched on. The restart has run only against a pretend Pi: real copying, stand-ins for `ssh`, `sudo` and `systemctl`.

## Open questions, and the fallback for each

| # | Question | If the answer is bad |
|---|---|---|
| **1** | **Do the kit's servos keep up at speed 3?** Their speed isn't published; the walk asks for up to about 375 °/s on the tests' set drive, and about 410 °/s with the sticks moved about at random. With the body raised to its highest (100 mm), these become about 470 and 540 °/s. | Stay on speeds 1–2, or lengthen the last entry of `swing_s` in the robot file. |
| **2** | **Does the pad-quiet rule misfire with the pad paired to a phone?** With the pad paired to the Pi it did, and the program now asks the pad instead. A page can't ask. Not measured: the owner drives with the pad paired only to the robot. | Pair the pad to the Pi. Or set `pad_quiet_s` to 0, which also stops the asking: a pad that is gone then keeps the robot walking until Linux notices: about 3 s with its batteries out, 7.6 s when it was carried out of range. |
| **3** | **Does the Xbox pad stay paired with a Pi 5?** It pairs, and reconnects after its batteries were out. Longer use is not tried yet. | Pair it with the phone and drive through the page. Or try the xpadneo driver; the program already handles its stick layout. |
| 4 | Do the head servos turn the way the robot file guesses? | Flip `sign` in `local.toml` (bench step 7). |
| 5 | Which battery reading is which pair? | Swap the two channels in `local.toml` (bench step 3). |
| 6 | Is the rest height right? | Bench step 6 says what to set: 0 with a calibration made on the sheet, where the hips' height is already inside the calibration ([calibration.md](calibration.md), finding 1). Too high makes the robot hop as it wakes. |
| 7 | Does servo power stay off after the program has exited? **No** (measured on 23 December 2026): it comes back by itself 5 to 23 s later, with S2 on. | It only matters if the servo boards are still sending pulses. `release` stops those, unless a board can't be reached: then the program leaves servo power off as it ends ([design.md](design.md), "The power lock"; not tried on the board yet). The S2 switch always works. |
| 8 | Does an iPhone reconnect after the page has been in the background? | iOS 26 can hang such a reconnect. The page reloads itself when it can reach the robot but can't open the socket three times running. |
| 9 | Do all chips answer at 400 kHz I2C? | Remove the `i2c_arm_baudrate` line that `setup_pi.sh` added to `/boot/firmware/config.txt`. Updates then take about 12 ms of each 20 ms. |
| 10 | Can the phone reach the robot on the network it will live on? | See "No shared Wi-Fi" above. Bench step 1b finds out before the robot is built. |
| 11 | Does the phone lock while you drive by pad? A Galaxy Z Fold 7 did, after about 3 minutes. An iPhone is not tried yet. | Lengthen its auto-lock. Or serve https (`--cert`, `--key`), so the page can keep the screen on. |
