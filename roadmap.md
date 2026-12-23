# Later features

A note for after the robot drives well from the pad and the phone. These were asked for on 22 December 2026, to be added at a slower pace:

1. Make it a bit bigger.
2. Give the legs more joints, with a joint structure like a crab's legs.
3. Add crab arms with claws or hands, for handling objects.
4. Give the user proprioceptive feedback: grip strength, and any resistance to the robot when it walks.
5. Eventually, use an AI model to teach it to climb stairs.
6. Keep its AI models and pipelines as compatible as possible with the MicroDuck from Pollen Robotics, which is on order.
7. Eventually, drive it with a Steam controller and a Steam VR headset.
8. More sensors that help the robot move through the world (asked for on 23 December 2026). The first of them, for seeing ahead, are designed in [see-ahead.md](see-ahead.md): a wide camera, a grid of distances and a lidar.

Nothing below is built. The facts about products come from web research done on 22 December 2026 and were not checked again; prices and versions will have moved. Sources are at the end.

## The short version

- **One choice shapes most of the list: servos that report back.** The kit's servos can't say where they are or how hard they push. Grip strength, walking resistance and MicroDuck's training pipeline all need servos that report position, speed and current. Stair climbing needs either those or cameras. So the bigger body should be built on bus servos, not on the kit's.
- **Share MicroDuck's training stack, not its policies.** Its runtime refuses any policy that isn't shaped for a MicroDuck. The same simulator, training code, servo models and file formats can serve both robots.
- **The Steam controller is a small job; the headset is a larger one.** The controller is one more input reader on the Pi. The headset needs https, a wider camera and video frames stamped with where the head was pointing.

## What each feature needs

### 1. A bit bigger

- The torque a leg needs grows with its length times the robot's weight. The kit's servo torque isn't published, so scaling up on those servos is a gamble.
- A candidate found for legs: **Feetech STS3215**, a bus servo with 19.5 kg·cm at 7.4 V or 30 kg·cm at 12 V, 55 g, about $22–31. It reports position, speed, load, voltage, temperature and current.
- In the software a bigger body is new numbers in the robot file: leg lengths, where the legs mount, stance and step sizes. The walk, the app's drawing and the tests read that file.
- A bigger robot on unprotected cells is a bigger risk: plan for protected cells or a pack with its own protection board.

### 2. Legs with more joints, like a crab's

- **A crab's walking leg** has six hinges between the body and the tip. From the body out: one swings the leg forward and back, one lifts it, a small one, the big "knee" (merus–carpus), then two more before the pointed tip. Each is a plain hinge, set at an angle to its neighbours. (From memory of the anatomy: check a reference before designing parts.)
- **The robot today** has the first two and the knee: turn, lift, knee.
- **A crab-style leg adds one or two hinges past the knee.** The leg can then fold into a crab's "Z", keep its tip pointing straight down as the body moves, and reach up onto a step.
- A crab walks sideways because its big hinges bend in the plane pointing out from its body. This robot's walk already treats every direction alike, so it goes sideways as fast as forwards.
- **Open design question: a third axis at the hip.** Asked for on 23 December 2026, in the owner's words: "in future versions, I'd like the hip joints to function more like a ball joint (so that the legs can rotate along a third axis, for movements that are currently restricted with the existing design), and would likely need a third servo at the hip joint for each leg. I have access to a laser cutter and 1/4" acrylic, if parts need to be remade. I would need help with this design, I'm not sure if three servos per leg at each hip joint makes sense, or if there's a better way to design a ball joint."
  - Nothing is decided. It needs a design session of its own, together with the extra joints above.
  - To work with: a laser cutter, and 1/4" acrylic for parts that have to be remade.
- **In the software:**
  - `kinematics.py` solves a three-joint leg exactly. A leg with more joints than a foot position needs must be given a rule for the spare ones, such as "keep the last segment upright". With a rule it can be solved exactly again.
  - The robot file gets a list of joints per leg, and the fixed joint order grows. Decide that order once: a learned policy depends on it.
- **Count the servos first.** Six legs of four joints, two arms of three joints and a claw, and the head come to 34. The kit's two servo boards have 32 channels. Bus servos chain on three wires and have no such limit.

### 3. Arms with claws or hands

- A servo in **current-limited position mode** closes until it meets a set force, which gives a gentle grip and a rough reading of how hard it grips. The small Dynamixel **XL330-M288** (18 g, the servo MicroDuck uses) has that mode. Gear friction makes current a coarse measure of force.
- LeRobot already limits torque and current on the gripper of its SO arm, and is a good fit for recording demonstrations with the arms.
- In the software the intent message gains arm and claw fields, and the app gains controls for them. On a pad, the spare inputs are the D-pad left/right, View and the left stick's click; a Steam controller adds trackpads and back buttons.

### 4. Feeling what the robot feels

| | What it can sense | How |
|---|---|---|
| **The kit as it is** | nothing | hobby servos report nothing |
| **Cheap additions to the kit** | foot on the ground: yes or no | a switch in each foot tip |
| | something pushing back on a leg | supply current per leg: two INA3221 boards cover six legs (no hexapod test of this was found; lifting a leg also raises its current) |
| | tilt, bumps | the motion sensor already on the board (MPU6050, unused so far) |
| **Bus servos** | position, speed and load of every joint, 50 times a second | read from the servo bus |

Getting it to the user:
- **Rumble.** A pad paired to the Pi already rumbles for events (stood, stopped, cells low). Strength can follow grip force or leg load the same way. An iPhone can't vibrate from a web page, in the phone or in a pad paired to it.
- **The app's leg drawing** already shows each foot up or down. A load number per leg could colour it.
- **VR controllers**, later, for grip.

In the code: the body's interface has a `read_feedback()` that returns nothing today. Real readings go there, then into the state message, then onto the screen and the pad.

### 5. Stairs, learned

What the research found:
- **A cheap hexapod has climbed real stairs:** a team at UC Berkeley, with a Hiwonder SpiderPi (bus servos, about $600). Its policy saw the stairs through a depth camera and a tracking camera, and used no joint feedback. No code was released.
- **A blind one too:** a 25.5 kg hexapod climbed 3–20 cm real steps from joint sensing and a motion sensor at 50 Hz. No code released.
- **Open code exists for simulation only.** In one project a learned correction on top of a tripod gait climbed 10 cm steps in simulation, where the plain gait failed at 8 cm and pure learning climbed none. Another (Z.O.E.) trains a hexapod of 18 ST3215 servos, the candidate above, on 4 cm steps; it is marked as not for hardware.
- No open project was found with a small hexapod running a learned policy on real hardware.

For this robot:
- **Start with 3–5 cm steps.** With about 20 cm of leg reach, 8–10 cm is a good goal. An 18 cm house stair probably needs longer legs, more torque and a camera.
- **Keep the hand-written gait and learn a correction on top of it.** That is why the gait is its own module, and it worked in the simulation result above.
- Climbing blind (no camera) needs joint position and speed, the motion sensor's turn rate and which way is down, and the last action sent. With a depth camera the Berkeley robot did without joint feedback.
- Either way it needs a simulator model of the robot with weighed parts, and a fitted model of each servo type.

### 6. Working with MicroDuck

MicroDuck as found: $399, 15 Dynamixel XL330-M288-T servos, walking policies that run at 50 Hz as ONNX files (65 inputs, 15 outputs), open code under Apache-2.0.

| MicroDuck's piece | Can the crab share it? |
|---|---|
| Training: mjlab (MuJoCo Warp), PPO, BAM servo models (`microduck_rl`) | **Yes: this is the part to share.** It needs a simulator model of the crab and its own training task |
| BAM servo models | Published for STS3215 and XL330-M288. Any other servo must be fitted first |
| `rustypot`, the servo bus library | Yes: it drives both Dynamixel and Feetech servos, and has Python bindings |
| ONNX policies at 50 Hz | The format and rate, yes. The crab's loop already runs at 50 Hz |
| Its trained policies | No: they are for a two-legged body |
| Its runtime on the robot | No: it accepts only MicroDuck-shaped policies |
| Command convention: forward speed, sideways speed, turn rate, head | Worth matching, so one app, one pad layer and one LeRobot-style adapter could drive both |
| LeRobot | MicroDuck support was an open pull request (#4938). LeRobot suits arm demonstrations and high-level driving, not training a gait |

What to do early so this stays possible:
- **Buy servos that have a BAM model** (STS3215 for legs, XL330-M288 for small joints).
- **Weigh every part** when building the new body: the simulator model needs real masses. Pollen exports theirs from Onshape with `onshape-to-robot`.
- **Keep one fixed joint order, home pose and sign convention in one file.** That is the robot file.
- Today's intent is a share of top speed, from −1 to 1. Add real units (m/s, rad/s) beside it when a shared adapter is wanted.

### 7a. Steam controller (the 2026 model)

- **Pair it with the Pi, not the phone.** No sign was found that phone browsers can read it.
- **Raspberry Pi OS can't read it as a game pad yet:** Linux supports it from kernel 7.3, and Pi OS was on 6.18. Until then, read it through **SDL3** (version 3.4.10 or later), which talks to the controller directly. The Python binding found, PySDL3, was still a beta and downloads SDL on its first run.
- In the code: one more reader beside `gamepad.py`, sending the same intent. A program run as a service will probably need a udev rule to open the controller.
- Not confirmed anywhere: a Steam controller over Bluetooth to a Pi 5.

### 7b. Steam VR headset (Steam Frame)

- **Least work: a WebXR page served by the Pi.** The Frame's Chromium browser has run WebXR since a SteamOS update on 1 December 2026, and the same page should work on a Quest.
- **WebXR needs https.** The program already takes `--cert` and `--key`. A home-made certificate authority (mkcert) installed on each device is the usual way on a home network. Whether the Frame's browser accepts one was not confirmed.
- **Never fix the video to the head.** Draw each picture on a surface placed in the world at the angle the camera had when it took that picture. Head turns then redraw at the headset's own rate, however late the video is. In one telepresence study the video was 40 ms behind but the robot's head lagged 100–130 ms, and this is how they hid it.
- **Take the robot's own turning out of the view.** In a 36-person study (with recorded 360° video) that cut the median sickness score from 18.7 to 11.2.
- So: **stamp every video frame with the head's pan and tilt at capture.** Hobby servos don't report their angle, so today that would be an estimate; servos with feedback fix it.
- The intent already carries an absolute head angle (`pan_to`, `tilt_to`), which is what a headset sends.
- **Lens before stereo:** a wide or fisheye lens helps more than two cameras at first. The Camera Module 3 Wide (102° × 67°) is narrower than the headset's view.
- Video is MJPEG today. WebRTC would cut the delay.
- Code worth reading first: SpesRobotics `teleop` (WebXR pose into Python, https built in), telegrip (Quest to robot arms over a WebSocket), Vuer, Open-TeleVision (a head-steered stereo camera), LeRobot's teleoperators.

### 8. Sensors for moving through the world

- **Seeing ahead comes first,** the owner's choice of 23 December 2026 over feeling the ground (foot switches and a current sensor, which are in feature 4's table). The design is [see-ahead.md](see-ahead.md): a wide camera on the head, an 8×8 grid of distances under it, a small lidar on a plate, and a depth camera later with the stairs. Nothing of it is ordered or built.
- **For the driver and for the robot by itself,** "both from the start": the readings are kept raw, with their times, and the phone's pictures are made from them.
- They plug into USB and the camera port, stay out of the walking loop, and stop, slow or steer nothing.

## Already in place for these

- The robot is one file; the walk, the app's drawing and the tests read it.
- The walk is separate from the servos and from the controller, so a learned policy can replace or correct it.
- The body sits behind a small interface with a feedback call, and a simulated body already stands in for it.
- Every input sends the same intent message over a documented WebSocket.
- The loop runs at 50 Hz with a fixed joint order.
- The program can serve https.

## All necessary code open source and shareable

The owner, 23 December 2026: "In the future, I want all necessary code to be open source and shareable."

This program is open source (Apache-2.0). The libraries it uses are open source too, each under its own licence, as PyPI gave them on 23 December 2026: aiohttp (Apache-2.0 and MIT), evdev and gpiozero (BSD-3-Clause), picamera2 (BSD-2-Clause), lgpio (the Unlicense), Pillow (MIT-CMU), dbus-python (MIT, with parts under GPL-2.0-or-later or AFL-2.1). What still needs Freenove's code, whose licence forbids commercial use:

| Needed for | Freenove's part | Open replacement |
|---|---|---|
| Holding the servos while the legs go on | `servo.py` | `python3 -m crab pose assembly` sends the same angles to all 20 servos (compared on 23 December 2026). Not yet tried on the robot |
| **Calibration** | their server, their client and the `point.txt` file they write | **None yet.** This program can only take their file over. A calibration step of its own is designed in [calibration.md](calibration.md); it is not built |
| Trying the ultrasonic sensor | `ultrasonic.py` | the sensor code being designed, on gpiozero |
| Telling a fault in the robot from a fault in this code | their server | none needed: the robot runs without it |

One piece of a later feature is free to pass on but not open source, accepted by the owner by name on 23 December 2026 ("Yes, named exception"):

| Needed for | The piece | What it falls short in |
|---|---|---|
| The 8×8 grid of distances in [see-ahead.md](see-ahead.md) (ST's VL53L5CX) | the sensor's start-up file, 86 kB, which the host must send at every start | ST publishes it under the BSD-3-Clause licence, so anyone may copy, change and pass it on. It is a finished binary: no source was found. It is installed on the small board that reads the sensor, with Adafruit's library; this repository does not hold it |

- The Pi's own start-up firmware is closed. It comes with the board and can't be replaced.
- For the later features, check the licence of each servo library, simulator, training code and model before choosing it.

## A possible order

1. Bench-test and tune the kit as it is ([bench-test.md](bench-test.md)).
2. Small additions to the kit: read the motion sensor, add foot switches or current sensing, show a first "feel" in the app and on the pad. The Steam controller reader fits anywhere.
3. Choose the servos and build **one** new leg on the bench: four joints, bus servos. Measure its real strength and how fast its servos can be read.
4. Make the simulator model and train a flat-ground walk with MicroDuck's stack, to prove the pipeline before it matters.
5. Build the bigger body, then the arms and claws, then grip feedback.
6. https, a wide camera and the WebXR page.
7. Stairs: the gait plus a learned correction, 3–5 cm first.

## To decide when the time comes

- **Servo family:** STS3215 (strong, cheap) for legs, XL330-M288 (small, shared with MicroDuck) for claws, or one family throughout.
- **Supply:** two cells in series as now (7.4 V), or three (12 V) for half as much torque again from an STS3215.
- **Joints per leg:** four or five. And whether the arms also walk.
- **Where to publish it** is settled. The code is under Apache-2.0, as MicroDuck's is ([LICENSE](LICENSE)). The owner asked for an open source app, and the repository, [olinesn/crab-robot](https://github.com/olinesn/crab-robot), is public.

## Sources (as found on 22 December 2026)

- MicroDuck: <https://pollen-robotics.com/microduck/press-kit/> · <https://github.com/pollen-robotics/microduck_rl> · <https://github.com/pollen-robotics/microduck> · <https://github.com/pollen-robotics/rustypot> · LeRobot pull request <https://github.com/huggingface/lerobot/pull/4938>
- Servo models: <https://github.com/Rhoban/bam> · STS3215: <https://docs.waveshare.com/ST3215_Servo> · XL330-M288: <https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/>
- Stairs: Berkeley SpiderPi <https://arxiv.org/html/2412.10628v1> · blind hexapod <https://arxiv.org/html/2511.03167v1> · gait plus learned correction, simulation <https://github.com/harishfaqot/Hexapod-Reinforcement-Learning> · Z.O.E., simulation <https://github.com/Rithwik-Ravi/Z.O.E.-Hexapod-Isaac-Lab-Reinforced-Learning>
- Steam controller: Linux driver <https://github.com/torvalds/linux/blob/master/drivers/hid/hid-steam.c> · SDL3 driver <https://github.com/libsdl-org/SDL/blob/main/src/joystick/hidapi/SDL_hidapi_steam_triton.c> · <https://github.com/Aermoss/PySDL3>
- Steam Frame and WebXR: <https://store.steampowered.com/sale/steamframe> · SteamOS notes <https://store.steampowered.com/news/app/4165890/view/694278903563291555> · <https://www.w3.org/TR/webxr/>
- Head-steered video: Schwarz & Behnke 2021 <https://ar5iv.labs.arxiv.org/html/2109.11373> · the 36-person study <https://arxiv.org/html/2509.26439v1>
- Teleoperation code: <https://github.com/SpesRobotics/teleop> · <https://github.com/DipFlip/telegrip> · <https://github.com/vuer-ai/vuer> · <https://github.com/OpenTeleVision/TeleVision> · <https://github.com/huggingface/lerobot>
