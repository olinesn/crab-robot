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
| `server.py` | web server: the app's files, the WebSocket, the video, the PIN |
| `camera.py` | Pi camera → JPEG stream. The camera runs only while someone is watching |
| `hardware/pi.py` | the kit's board: servo drivers, battery reader, servo power switch, buzzer |
| `hardware/sim.py` | a pretend body, for running everything with no robot |
| `watchdog.py` | tells systemd the loop is alive |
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
| from the robot | `{"t":"state", …}` | 10 times a second: mode, who is driving, speed, gait, how fast it is really walking, head angles, every foot, cells, fault, recent events, pad, camera |

The video is `/video.mjpg`. `/api/info` and `/api/login` handle the PIN.

## Run it

**With no robot**, on any computer with Python 3.11 or later. Everything runs: the walk, the page, the video (a drawn test card that pans with the head).
```bash
cd ~/Documents/third-hand/crab-robot/code
uv run --no-project --with aiohttp --with pillow python -m crab --sim
```
- Open <http://localhost:8080>. The keyboard works: Space stands, W A S D walks.
- From a phone on the same Wi-Fi: `http://<this computer's name>.local:8080`.
- `--sim-volts 6.7` shows the low-cells warning, `6.3` the flat-cells stop. `--pin 2468` makes it ask for a PIN.

**On the Pi** (Raspberry Pi OS 64-bit):
1. Build the kit with Freenove's tutorial, including its own tests and its calibration. Their `servo.py` holds the servos in place while the legs go on.
2. Copy [code/](code/) to the Pi, then in that folder run `bash setup_pi.sh` and reboot. The program now starts at boot.
3. On the phone, on the same Wi-Fi: `http://<the Pi's name>.local`. "Add to Home Screen" gives it an icon.
4. Before the first drive, go through [bench-test.md](bench-test.md).

- **Never run Freenove's server at the same time:** both would drive the same servo boards.
- Log: `journalctl -u crab-robot -f`. It prints the address of the app when it starts.
- Bench commands need the boards to themselves, so stop the program first:
```bash
sudo systemctl stop crab-robot
```

| Command | What it does |
|---|---|
| `python3 -m crab check` | looks for the chips, cells, camera and pad. Moves nothing |
| `python3 -m crab release` | servos limp and unpowered, now |
| `python3 -m crab pose assembly` | holds the pose the servo horns were fitted in |
| `python3 -m crab pose calibration` | puts every foot on its mark of the kit's calibration sheet |
| `python3 -m crab pose stand` | stands still at walking height |
| `python3 -m crab joint RF.femur 20` | holds one joint at an angle; every other servo stays limp |
| `python3 -m crab import-calibration point.txt` | takes over the calibration made with Freenove's client |

Add `--sim` to `pose` or `joint` to print the servo angles without sending them.

### Settings for this one robot

Put them in `code/local.toml` on the Pi. It has the same layout as the robot file, holds only what differs, and stays out of git:
```toml
[server]
pin = "2468"           # the app and the video then ask for it

[head.pan]
sign = -1              # if the head turns the wrong way (bench step 7)

[stance]
rest_height_mm = 28    # as measured (bench step 6)
```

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
- If it says connected but keeps blinking and drops after a couple of minutes, set `Privacy = device` and `JustWorksRepairing = confirm` under `[General]` in `/etc/bluetooth/main.conf`, restart Bluetooth, `remove <address>` and pair again.
- `python3 -m crab check` lists the pad once it is connected. The program finds it by itself, whenever it connects.
- Linux gives the pad one of two stick layouts, depending on the driver. The program tells them apart by itself.

**Or with the phone**, in the phone's Bluetooth settings. Then open the page and press any button: a browser shows a pad to a page only after a press. That first press does nothing to the robot, except B, which always stops it.

## Tests

```bash
cd ~/Documents/third-hand/crab-robot/code
uv run --no-project --with pytest --with aiohttp --with pillow python -m pytest -q
```
That also runs the phone app's own tests (`node --test tests/js/`) when Node.js is installed. Nothing in them needs a robot, and time is a number the tests move forward themselves, so the whole suite takes about 15 seconds.

| Tests | What they check |
|---|---|
| `test_kinematics.py`, `test_stock.py` | the leg maths, and that the servo angles sent are the ones the kit's own formulas give |
| `test_gait.py` | as a floor would: feet on the ground never slide, enough feet are down, the body's middle stays over them, no joint is asked for more than it can do |
| `test_controller.py`, `test_intent.py` | standing, sitting, driving, every stop rule, batteries, faults |
| `test_hardware_pi.py` | the board driver against stand-ins that behave like the real chips, register by register |
| `test_gamepad.py`, `test_camera.py`, `test_server.py` | the pad reader, the camera, and the server over real HTTP and WebSocket on this computer |
| `test_model.py`, `test_cli.py`, `test_pi_files.py` | the robot file, the command line (including one run of the whole program), and the Pi setup files |
| `tests/js/`, `test_app_js.py` | the phone app in a stand-in browser, and the app against the robot's real messages in both directions |

## Tested here, and not yet

**Tested here** (a Mac, simulated robot, 22 December 2026):
- 292 Python tests pass on Python 3.11, 3.13 and 3.14, and 46 app tests on Node 26.
- The servo angles match the kit's own formulas to within 0.0001°, and to within 0.002° with a calibration loaded, over 120 foot positions. (The kit's code then rounds to whole degrees; this doesn't.)
- In all three gaits at all three speeds, and with the sticks thrown about at random: no foot on the floor slides, and no joint leaves its limits.
- The whole program, started as a real process with `--sim`: stands, walks, streams video, and sits down when told to stop.
- The page in a real browser at phone size against the simulated robot: stand, walk and aim the head by keys and by the on-screen sticks (with a mouse and with made-up finger events, not a real finger), STOP, help, PIN, low-cells warning, upright and sideways.
- A pad means the same on the phone as on the robot: the same stick positions give the same intent through both paths.

**Not tested yet:**
- **Anything on the real robot.** The board driver, the camera, the pins and the real pad reader have never run on a Pi.
- **A real Xbox pad**, on the Pi or through a phone. The research found no confirmed report of one on a Pi 5 over Bluetooth.
- **Real phones.** The page has only run in a desktop browser.
- **The web library as Raspberry Pi OS packages it** (aiohttp 3.8 or 3.11). The tests ran on aiohttp 3.14.
- **`setup_pi.sh` and the service file.** They are checked for syntax and against the program, not run.

## Open questions, and the fallback for each

| # | Question | If the answer is bad |
|---|---|---|
| **1** | **Do the kit's servos keep up at speed 3?** Their speed isn't published; the walk asks for up to about 350 °/s. | Stay on speeds 1–2, or lengthen the last entry of `swing_s` in the robot file. |
| **2** | **Does the pad-quiet rule misfire?** A stick held very steady might report nothing for 1.5 s and stop the walk for a moment. | Raise `pad_quiet_s`, or set it to 0. With 0, a pad that walks out of range keeps the robot walking until Linux drops the link (some seconds). |
| **3** | **Does the Xbox pad pair and stay paired with a Pi 5?** | Pair it with the phone and drive through the page. Or try the xpadneo driver; the program already handles its stick layout. |
| 4 | Do the head servos turn the way the robot file guesses? | Flip `sign` in `local.toml` (bench step 7). |
| 5 | Which battery reading is which pair? | Swap the two channels in `local.toml` (bench step 3). |
| 6 | Is the rest height right? | Measure it and set `rest_height_mm` (bench step 6). Too high makes the robot hop as it wakes. |
| 7 | Does servo power stay off after the program has exited? | It only matters if the servo boards are still sending pulses, and `release` stops those. The S2 switch always works. |
| 8 | Does an iPhone reconnect after the page has been in the background? | iOS 26 can hang such a reconnect. The page reloads itself when it can reach the robot but can't open the socket three times running. |
| 9 | Do all chips answer at 400 kHz I2C? | Remove the `i2c_arm_baudrate` line that `setup_pi.sh` added to `/boot/firmware/config.txt`. Updates then take about 12 ms of each 20 ms. |
