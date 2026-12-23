# Seeing ahead: a wide camera, a grid of distances and a lidar

A design, asked for by the owner on 23 December 2026 as the first step of feature 8 in [roadmap.md](roadmap.md) ("More sensors that help the robot move through the world"). **Nothing here is ordered or built.** The owner made nine choices the same day; each is marked where it applies. The build's parts are at the end.

Other files: [sensors.md](sensors.md) (tilt and distance from the kit's own two sensors, whose pattern this follows) · [design.md](design.md) (how the robot is driven, what stops it) · [bench-test.md](bench-test.md) (the bench steps) · [see-ahead-plate.svg](see-ahead-plate.svg) (the lidar's plate, at 1:1)

## The design in a few lines

- **Three parts, ordered together.** A wide camera in the kit camera's place on the head. An 8×8 grid of distances, fixed under the head and tilted down at the floor ahead. A small spinning lidar on a plate above the cover. A depth camera comes later, with the stairs.
- **Who they are for:** "Both from the start", the owner's choice: the owner's own driving, and the robot acting by itself one day. So every reading is kept raw, with its time, and the pictures for the phone are made from that.
- **What each one shows.** The camera: nearly twice as wide a picture. The grid: how far the floor and what stands on it are, in a strip ahead of the body. The lidar: walls and furniture all round, at one height.
- **What none of them shows:** the spots where the feet land. A lidar on this robot looks over nearly everything it can trip on. ["What each one can't do"](#what-each-one-is-for-and-what-it-cant-do) has the numbers.
- **Everything plugs into USB or the camera port.** No new chip on the servo boards' bus, and no wire on the Pi's pins.
- **The readings never enter the walking loop.** A second small program reads the lidar and the grid, and hands the web server a small picture ten times a second. If it stops, the page shows empty tiles and the robot walks as before.
- **Display only.** Nothing stops, slows or steers because of these readings. ["Display only"](#display-only) says what would have to be true first.
- **Each part is tried first with the Pi alone,** on its USB supply. Nothing is fixed to the robot before its first walk, and nothing runs from the robot's own cells until the low supply on switch S1 is explained.
- **Open source,** as the owner asked, with one exception the owner accepted by name: the grid sensor's start-up file, which anyone may copy and pass on but which has no source.
- **Cost:** about $195 to order now, or $225 with the longer-range grid sensor as well, at the prices of 23 December 2026, before shipping. The lidar is $96 of it. Posts and screws, about $15, wait until the head is measured.

## The owner's choices

All on 23 December 2026, in the owner's words where quoted.

| Question | Choice | What follows |
|---|---|---|
| What should the next sensors do first? (asked by the coordinating session) | "See ahead", over "Feel the ground" | this design |
| Who are the pictures for first: your own driving, or the robot finding its own way one day? | "Both from the start" | all three parts are designed and ordered together; readings are kept raw, with their times |
| The 8×8 sensor needs an 86 kB start-up file from its maker, free to pass on but with no source. Accept it as a named exception? | "Yes, named exception" | it is listed by name in [roadmap.md](roadmap.md) |
| Write the note in the order wide camera, grid, lidar? | "Review the plan first" | an outside review ran before this note was written. Its main finding moved the grid off the head (below) |
| Should the grid look where the robot walks, or where you look? | "Where the robot walks" | fixed under the head, tilted 30° down; shown in a tile of its own, not over the video |
| What is on hand? | a soldering iron in use, "a Pico or RP2040 board" (which one: "Not sure yet"), and another Pi camera, given as an Amazon listing (B092Z9M5V3) that could not be opened | boards with bare pads are fine; the small board stays on the list until the drawer is checked |
| Which lidar: the STL-19P or the RPLIDAR C1? (asked after the deep review of this note) | "STL-19P, as listed" | the parts list, the plate's holes and build part 4 stand as written |
| May the first build part, which is fed made-up readings only, start before the robot's first walk? | "Wait, trials only" | `CLAUDE.md`'s rule holds: no build part starts before bench steps 1b to 11 have reported back. Only the bench trials run when the parts arrive |
| What is printed on the spare Pi camera? | "Buy the wide one anyway" | the wide camera stays on the order |

Also offered, and not chosen: the grid on the head, lying over the video; one grid in each place; the lidar first, as in the starting outline; the camera and the grid only, with the lidar left undecided; the RPLIDAR C1; deciding the lidar after S1 is measured; an exception to the rule for build part 1.

## How the starting outline changed

The coordinating session's outline was a guess to test: lidar first, then an 8×8 sensor on the head, then a wide camera on the Pi's second camera port, then a depth camera.

| The outline said | What the facts say | So |
|---|---|---|
| The hips stand 45 mm above the floor | The first build keeps the kit's own stance: the belly 45 mm clear ([calibration.md](calibration.md), finding 1). The hips are then about 66 mm up, and the top of the main plate about 112 mm | every height here is counted that way. The feet's places hardly move: they rest 182 mm ahead of the body's middle and land up to 232 mm ahead |
| A lidar first | It shows one height, about 22 cm up. It sees no floor, no drop and nothing lower than itself. It needs the only new mechanical part and the most current | it is ordered with the others and goes on the robot last |
| The lidar must clear the knees | It must clear the head, which is taller: 205 mm at its highest, against 177 mm for the legs' tops at worst | a small plate on posts above the cover, not a big one above the legs |
| An 8×8 sensor on the head, beside the camera | On the head it sees the near floor only while the head looks at the ground, when the driver sees nothing ahead. Its angle is then only as good as a hobby servo's | fixed under the head instead (the owner's choice) |
| A wide camera on the second camera port, on the plate | From the plate it would look at the back of the head: straight ahead, no floor nearer than about 1.6 m | on the head, in the kit camera's place. The second port stays free |
| LD19 as the lidar | Discontinued. Its successor is the STL-19P | STL-19P, with the RPLIDAR C1 as the alternative |
| A ring of small distance sensors, or a depth camera straight away | A ring needs eight 8×8 sensors for the full circle, or gives a few single numbers. Most depth-camera families need closed software on the Pi | neither now |

## What each one is for, and what it can't do

Heights are above the floor, for the first build's stance. They come from Freenove's 3D model of the kit and from the robot file, not from the real robot: see ["Not measured"](#not-decided-not-known-not-measured).

| | Wide camera | Grid of distances | Lidar |
|---|---|---|---|
| **Shows** | 102° across and 67° up and down, where the kit's camera shows about 54° and 41° | 64 distances in a square of 45° by 45°, 15 times a second | about 500 distances per turn, all round, 10 turns a second, out to 12 m |
| **Sits** | on the head, 143 mm up when level | under the head's tab, about 100 mm up, tilted 30° down | on a plate above the cover; its beam about 221 mm up |
| **Floor it reaches** | head level: from 34 cm ahead of the body's middle. Head fully down (40°): from 15 cm to over a metre | by geometry from 17 to 85 cm ahead of the middle. A grey floor probably answers to about 64 cm in the dark and about 48 cm in daylight of 5,000 lux, 43 cm in the corner squares (worked out, not measured) | none |
| **The spots where the front feet land** (217 to 232 mm ahead, 132 mm to each side) | in the picture, with the head down | **not seen**: they lie 38 to 40° to the side of its middle ray, and it sees 22.5° to each side | not seen |
| **Straight ahead, one second of walking past the feet** (44 cm ahead) | in the picture | seen: the strip is about 14 cm wide where the feet land and 35 cm wide half a metre ahead | only what is 22 cm tall or more |
| **Can't** | give a distance; see in the dark | tell a hole from a black mat, a shiny floor or strong sun: all four give no reading. See to the sides or behind | see anything lower than its beam, any drop, glass unless nearly square on. A mirror gives wrong distances |
| **On the bigger body** | kept: the headset wants it | kept; two more turned outward would cover the feet's spots | kept; the plate is cut again |
| **For the stairs** | of little use | a coarse view of the next step | of no use: that is the depth camera's job |

- **One grid sees a strip down the middle.** It catches an edge or a thing that lies across the way. It does not see what is under a foot. Two more grids turned 30° outward would (worked out in `see_ahead_geom.py`, see [Facts](#facts-and-where-they-come-from)). They are left for later: the bracket leaves room for them.
- **Top speed is about 0.2 m/s** (115, 159 and 205 mm/s at speeds 1, 2 and 3, from the robot file). In the second a driver needs to see and react, the robot covers up to 20 cm.
- **"No reading" is never "clear" and never "a drop".** The same rule as "no echo" in [sensors.md](sensors.md). A grid square with no reading is drawn empty, and nothing is concluded from it.

### What walking does to each

Nobody knows yet how far this body pitches and rolls while it walks. A recording of the motion sensor while the robot walks will say. By [sensors.md](sensors.md) the first walk (bench step 11) is made with that sensor off and a second one with it on, and nothing yet writes its readings while the robot program walks.

| Tilt of the body | Lidar: where its beam meets a flat floor, from 221 mm up | Grid: what a ray 10° below level reads, from 100 mm up |
|---|---|---|
| 0° | never | 576 mm |
| 2° | 6.3 m | 481 or 719 mm |
| 3° | 4.2 m | 445 or 821 mm |
| 5° | 2.5 m | 386 mm or 1.15 m |

- **The lidar shows the floor as a wall** at those distances while the body leans that way. A new lidar's beam may itself lean by up to 2° (its data sheet).
- **The grid's far rows swing the most.** Its near rows, 30° and more below level, change by under a fifth at 5°.
- **Nothing corrects for tilt in the first build.** The pictures show the readings as they are, and the app's help says what a leaning body does to them. Correcting needs the body's true lean at that instant. The `tilt` on the screen is an average over half a second, and a foot's swing lasts 0.28 to 0.50 s, so it can't serve. That is a later step with its own design (see [Later](#later-each-on-the-owners-word)).
- **The camera's picture shakes.** Nothing is worked out from it.

## The parts

Facts from each maker's data sheet, read on 23 December 2026. Sources are in [Facts](#facts-and-where-they-come-from).

### Wide camera: Raspberry Pi Camera Module 3 Wide

| | |
|---|---|
| Sensor, view | Sony IMX708; 102° across, 67° up and down, 120° corner to corner |
| Modes | 2304×1296 (the whole sensor, up to 56 pictures a second); 1536×864 (the middle two thirds only); 4608×2592 |
| Size, weight | board 25 × 24 mm, 12.4 mm deep; 4 g. Its holes are where the Camera Module 2's are; the kit's camera has the older Module 1 layout, so the fit on the head is to be tried |
| Plugs in | the camera port, by a ribbon. The Pi 5 needs the 22-pin to 15-pin ribbon, sold in 200, 300 and 500 mm; the camera's own ribbon does not fit |
| Voltage | fed by the Pi through the ribbon; no pin of its own to wire |
| Draw | not stated by Raspberry Pi. Its documents count 250 mA for a camera; one user measured 160 to 225 mA |
| Focus | from about 5 cm; can be fixed, so that the lens doesn't hunt while the robot walks |

- **A plain swap would not be wide.** The program asks for 640×480 and names no sensor mode. By the camera library's own rule the Module 3 would then use its 1536×864 mode, the middle two thirds of the sensor, and the 4:3 picture trims the sides again: about 63° across. Worked out from the library's code; not tried. The cure is a change to `camera.py` (name the 2304×1296 mode, a 16:9 picture, fixed focus) and to the page, whose video box is 4:3 today. It is part 2 of the build, with its own test.
- **Alternatives:** Arducam's IMX708 boards (100° or 120° across, same driver); fisheye boards on the older OV5647 and IMX219 sensors (155° to 220°), which work with the Pi's own drivers but use the plain lens's colour settings, so corners may be dark or tinted; a USB fisheye camera that makes its own JPEG pictures.
- **Two cameras at once** work on a Pi 5 from one program, by the camera library's manual. Not needed here: the wide camera takes the kit camera's place and its port.
- **The owner's own camera** (the Amazon listing) is not identified. The owner chose to buy the wide one anyway; the spare can serve to try two cameras at once.

### Grid of distances: ST VL53L5CX on a carrier board, read by a small USB board

| | VL53L5CX (chosen) | VL53L8CX (the step up) | VL53L7CX |
|---|---|---|---|
| View | 45° × 45° | 45° × 45° | 60° × 60° |
| Zones, rate | 8×8 at 15 a second, or 4×4 at 60 | the same | the same |
| Range on a grey target (17 %), square on, 8×8: in the dark / in daylight of 5,000 lux | 1300 / 800 mm | 2450 / 1150 mm | 800 / 350 mm |
| Supply and signal levels | 2.8 or 3.3 V; signals up to 3.6 V | 3.3 V and 1.8 V; signals 1.2 or 1.8 V only on the bare chip | as the L5CX |
| Draw while measuring | 313 mW (about 95 mA at 3.3 V, 130 mA at most) | 215 mW | 313 mW |
| Light | 940 nm laser, Class 1 | the same | the same |
| Start-up file from the host | 86,016 bytes at every start; about 2.2 s at 400 kHz | the same size, another file | the L5CX's file |

- **The carrier: Pololu 3417** (VL53L5CX, 12.7 × 17.8 mm, 0.5 g, two holes for M2 screws 12.7 mm apart, bare pads to solder). It takes 3.3 to 5.5 V, and **its data lines follow its supply.** So it is fed 3.3 V from the small board, never 5 V: at 5 V its lines would be pulled to 5 V.
- **The reader: a small RP2040 board on USB.** Listed: Adafruit QT Py RP2040 (21.8 × 17.8 mm, USB-C, 3.3 V on its 4-pin socket). The owner's own Pico would do as well. The sensor's four wires (3.3 V, ground, data, clock) go to it; a USB cable goes to the Pi. Every signal is at 3.3 V, and none of them touches the Pi.
- **Why a small board and not the Pi's own pins:**
  - The kit's free I2C port is on bus 1, with the servo boards. A stuck chip there hangs the bus, and the stop rule then cuts servo power ([design.md](design.md), "When the I2C bus is in trouble").
  - A second bus on the Pi exists (`i2c2-pi5` on GPIO12 and 13). But the kit's connection board covers both of the header's 5 V pins and, in its newer version, the 3.3 V pin too. Which version this robot has is not yet known, and the free pins sit under the cover with about 12 mm above them.
  - No USB-to-I2C bridge found is good: one has no driver in Raspberry Pi OS's kernel, one seems to cut long messages short, one is slow.
  - On a small board the sensor is a USB device like the lidar. One reader program serves both, and neither can hold up anything on the Pi.
- **Why the VL53L5CX and not the VL53L8CX, which sees about twice as far:** an open reader exists for the L5CX and has been used by others (Adafruit's library and its example that sends 8×8 frames over USB, both MIT). For the L8CX on an RP2040 no reader with a usable licence was found, and Pololu asks for wires under 8 cm. By the sums the L5CX reaches the floor far enough ahead in a dim room (64 cm, against the 44 cm that one second of walking needs) and only just in daylight of 5,000 lux (48 cm; 43 cm in the corner squares). The first bench trial measures that on the owner's own floors. If it falls short, the L8CX is the step up, with a reader written from ST's own driver and the owner's word for its own start-up file (see [Licences](#licences)); because the daylight margin is thin, its carrier is on the list to order with the rest.
- **Alternatives looked at:** the VL53L7CX (wider, but only 350 mm on grey in daylight); the VL53L8CH, an L8CX that also gives the raw signal of each zone, which ST suggests for floor sensing (its driver and its file's licence were not read: a candidate if the L8CX is needed); single distance sensors such as the VL53L1X, which need no start-up file and give one number each; ams's TMF8829 (up to 48×32 zones, its file also free and without source, one seller, on a break); DFRobot's SEN0628, an L7CX with its own RP2040 and USB, whose firmware source was not found.

### Lidar: LDROBOT STL-19P (sold as the "D500 kit")

| | STL-19P (chosen) | Slamtec RPLIDAR C1 (the alternative) |
|---|---|---|
| Range: light target / dark target / nearest | 12 m / 8 m (4 %) / 0.03 m | 12 m / 6 m (10 %) / 0.05 m |
| Points, turns | 5,000 a second; 10 turns a second (6 to 13); a point every 0.72° | 5,000; 10 (8 to 12); 0.72° |
| Accuracy | ±10 mm to 0.5 m, ±20 mm to 2 m, ±30 mm beyond | ±30 mm |
| Beam above its base | 27.2 mm (from its drawing) | 29.8 mm |
| Size, weight | 54.0 × 46.3 × 35.0 mm, 45 g | 55.6 × 55.6 × 41.3 mm, 110 g |
| Fixing | three ears with through holes of 2.5 mm, sunk 2 mm for a screw's head: two 46.8 mm apart on a line 8.5 mm to one side of the spinning middle, the third 23.4 mm to the other side | four M2.5 threads from below on a 43 mm square; screws no deeper than 4 mm |
| Supply | 4.5 to 5.5 V; 290 mA running; **start current "TBD" in its data sheet** | 4.8 to 5.2 V; 230 mA running, 260 at most; **800 mA to start** |
| Signal | one data line out, 230,400 baud, 3.3 V (3.6 V at most); a speed input, 3.3 V | data both ways, 460,800 baud, about 3.3 V |
| To the Pi | through the kit's small USB adapter (a CP2102 chip): the Pi sees a USB serial port | the same kind of adapter |
| Motor | spins by itself at 10 turns a second while its speed pin is at ground. It takes no commands, but a square signal on that pin "can be used to control the start, stop and speed of the motor" (data sheet, 3.2) | spins only while a scan is asked for, on a command |
| Zero direction | along the line of the two holes; angles count clockwise seen from above | not read |
| Laser, light, life | 905 nm, Class 1; works to 60,000 lux; 10,000 hours | 905 nm, Class 1; 40,000 lux; life not stated |

- **Why the STL-19P:** 45 g against 110 g at the top of the robot, a dark-target range of 8 m, and a supply range of 4.5 to 5.5 V where the C1 asks for 4.8 V at least. The C1's 800 mA start is more than the 600 mA a Pi 5 gives all its USB ports together on this robot's own supply.
- **That reason may not last.** If the lidar gets its own 5 V converter on the robot, as [Power](#power) expects, the C1's start current stops mattering. The C1 then has three things for it: it stops on a command, its protocol document names it, and it costs $16 to $27 less. It weighs 65 g more. The owner was asked with both in front of them and chose the STL-19P on 23 December 2026. If the lidar does get its own converter, the choice can be looked at again before the plate is cut.
- **What the STL-19P gives up:** with its speed pin at ground it spins whenever it has power. Stopping it needs a signal on that pin, which the grid's small board could give at 3.3 V; how the kit's USB adapter wires the pin is not documented, so the trial looks with a multimeter. Its own development manual was not found: two library projects and one builder's notes say it sends the LD19's packet, whose manual is public.
- **Its window must be clear all round.** Head, posts, ribbon and cables all stay below the beam, or they show as fixed marks.
- **Other small ones:** the LD06 (smaller, 42 g, older); the STL-27L (25 m, four times the points, no USB adapter in the box); YDLIDAR's T-mini Plus (840 mA to start); triangulation lidars with lives of 1,500 to 2,200 hours. A lidar with no moving part reaches only 30 cm.

### Later, with the stairs: a depth camera

Not ordered now. Read so that the choice is ready.

| Family | The Pi must load | Meets the owner's rule? |
|---|---|---|
| RealSense D405 ($325; depth from about 5 cm; 60 g; 1.55 W) | nothing closed found: the library is Apache-2.0, and depth is worked out inside the camera | yes, as far as read. It needs a build from source: no ready package for the Pi's Python, and no confirmed install on this system |
| Orbbec Gemini 305 ($229) | closed filter libraries ship with its open library, and may be optional | only if it runs without them: to be tried first |
| Luxonis OAK-D | closed firmware, sent to the camera at every start | no |
| Arducam's time-of-flight camera | a library that comes only as ready-made binaries, with no licence stated | no |
| Stereolabs ZED | a closed kit that needs NVIDIA hardware | no |

- The Berkeley stair-climbing hexapod named in [roadmap.md](roadmap.md) used a depth camera looking 30° down and a tracking camera, both no longer made. It stands 37 cm high; its results don't carry over to a body this low.
- The owner's other parts add little for seeing ahead: a Lepton thermal camera sees heat, not shape; a MaixCAM gives no depth; a Pi Zero 2 W would be a second computer for little gain.

## The parts list

Prices and stock as each shop's page showed them on 23 December 2026, between 12:20 and 1:12 PM Eastern (the last cable at about 4:45 PM), before shipping and tax. Nothing is ordered.

**To order now.** Every bench trial runs from these.

| Part | Shop | Price | Stock that day |
|---|---|---|---|
| Raspberry Pi Camera Module 3 Wide | PiShop.us | $38.50 | in stock |
| Pi 5 camera ribbon, 22-pin to 15-pin, 300 mm (check the length against the kit's own ribbon on the head) | Adafruit 5819 | $3.16 | in stock |
| VL53L5CX carrier, Pololu 3417 | Pololu | $24.95 | 105 |
| QT Py RP2040 (not needed if the owner's own board serves) | Adafruit 4900 | $9.95 | in stock |
| 4-wire cable with a plug for the QT Py and bare ends for the carrier, 12 cm, Pololu 5520 (check the wire order before power) | Pololu | $1.44 | 206 |
| USB-A to USB-C cable, 15 cm, for the QT Py | Adafruit 4472 | $2.95 | in stock |
| D500 lidar kit: STL-19P, USB adapter, USB-A to micro-USB cable, 4-wire cable | Waveshare | $95.99 | in stock by the page's data |
| USB power meter that keeps the highest current, USB-C in and out (Mini OLED USB C Power Analyzer) | Adafruit 6271 | $14.95 | in stock |
| USB-C to micro-USB cable, 1 m, to put the meter in the lidar's lead | Adafruit 3878 | $3.50 | in stock |
| **Total** | four shops | **$195.39** | |
| Recommended with it: VL53L8CX carrier, Pololu 3419, so that the step up doesn't wait for the post | Pololu | $29.95 | 440 |
| **Total with it** | | **$225.34** | |

**To order after the head is measured.** No trial needs them, and two of their sizes are not settled.

| Part | Shop | Price | Stock that day |
|---|---|---|---|
| Four M3 posts, threaded at both ends, aluminium, about 40 mm (95947A069 is the 40 mm one) | McMaster-Carr | $1.49 each | not shown |
| M3 screws: 12 mm (2696) and 16 mm (2698), packs of 25 | Pololu | $2.38 and $3.31 | 27 and 48 |
| Three M2 screws of about 12 mm with nuts, for the lidar's 2.5 mm holes | not looked up | | |

- **The meter's limits.** Its page does not say whether USB data passes through it, nor how short a peak it catches. If no data passes, the current is read with the meter in the lead and the data is checked without it. A motor's first rush may be shorter than the meter can see: the Pi's own voltage reading and its low-voltage flag are watched beside it.
- **Shipping and arrival were not read:** each shop gives them only at checkout, for an address. Waveshare's page does not say where it ships from. The slowest parcel sets the date of the trials.
- **Other shops for the same parts:** the lidar kit at DFRobot (SEN0547), $119, "Only 19 Left". The wide camera at CanaKit, $37.95; out of stock at Adafruit and SparkFun. Adafruit's own VL53L5CX board, which plugs in without soldering, $19.95, went out of stock during the day. The RPLIDAR C1: Waveshare $79.99; DFRobot $69, out of stock; RobotShop $71.92 and Seeed $69 as read earlier in the day, when a second look was refused.
- **Amazon listings, found by search and not opened** (the app's browser refuses amazon.com, so no price or stock was read): Camera Module 3 Wide, B0BRY757NX; RPLIDAR C1 by WayPonDEV, B0CMTXV5RC; an LD19 kit by youyeetoo, B0B1QCV4XR, which is the discontinued model; ST's own VL53L5CX board, B0BGJ3GVHR.

## Licences

The owner's rule (23 December 2026): everything needed to build, calibrate and run the robot is open source and shareable.

| Needed for | Piece | Licence | May it be passed on with the program? |
|---|---|---|---|
| Wide camera | the IMX708 driver in the kernel; libcamera and Raspberry Pi's tuning module and files; picamera2 | GPL-2.0; LGPL-2.1-or-later and BSD-2-Clause; BSD-2-Clause | yes. All are the system's own packages; no closed file was found among them |
| Lidar | this program's own reader, written from the maker's published packet | Apache-2.0, as this repository | yes |
| | pyserial; the USB adapter's driver (`cp210x`, in the kernel itself) | BSD-3-Clause; GPL-2.0 | yes, as system packages |
| | the program inside the lidar | closed, as sold | not ours to pass on: the Pi never loads it |
| Grid | CircuitPython on the small board; Adafruit's VL53L5CX library | MIT; MIT | yes |
| | **the sensor's start-up file** (86 kB, ST's "firmware buffer") | **BSD-3-Clause, as published in ST's own GitHub projects. A binary: no source was found** | **yes, with ST's notice. It is not open source in the full sense: the owner's named exception** |
| Later: depth camera | librealsense | Apache-2.0 | yes |

- **The start-up file, exactly.** The chip keeps no program of its own: the host sends it 86,016 bytes at every start. ST publishes that file in its GitHub projects (`x-cube-tof1`, `stm32-vl53l5cx`) under the BSD-3-Clause licence, which permits "redistribution and use in source and binary forms, with or without modification", with no tie to ST's chips. Adafruit's library carries the same file, labelled BSD-3-Clause. Zephyr keeps it out of its own tree "since it contains binary firmware" and fetches it on request.
- **One copy must not be used:** a download of ST's X-CUBE-TOF1 from st.com puts a far stricter licence (SLA0081) over the same kind of file: only with ST's chips, and not passed on by itself. Take the file only as it comes with Adafruit's library or from ST's GitHub. What licence st.com's own download pages show today was not found.
- **No source for the file exists in public,** and no licence gives patent rights. This is a reading of the licence texts, not legal advice.
- **The exception names the VL53L5CX's file and no other.** The VL53L8CX's file is a different binary of the same size. Its licence was read as well: BSD-3-Clause in the same ST project (`x-cube-tof1`, in that chip's own folder), and one public copy of ST's separate download for that chip carries ST's SLA0103, which is close to BSD and grants no patent rights. The VL53L8CH's was not read. **Before anything loads the L8CX's or the L8CH's start-up file, a bench trial included, the licence of that chip's own file is read as the L5CX's was, and the owner is asked by name;** only then does the row in [roadmap.md](roadmap.md) change. Ordering the L8CX's carrier decides nothing, and trial B runs on the L5CX.
- **If the answer had been no:** no 8×8 chip found passes. The fallback was two or three single distance sensors, which load only a few settings.
- **Where it lives:** on the small board, installed with Adafruit's library. This repository holds the few lines that run on that board, and not the file.
- **Not used, and why:** `lds2d`, an Apache-2.0 library that reads both lidars, is marked by its author as not tried on these two models, and the packet is small enough to read in about a hundred lines of our own. Freenove's code is not used anywhere.

## Where each one sits

Heights in this section are above the top face of the main plate, the big six-sided plate the hips hang from; that face is about 112 mm above the floor when the robot stands. "f" is the distance ahead of the body's middle. The numbers are from Freenove's 3D model of the kit, which a community project publishes with Freenove's permission (credit: Freenove). They agree with the tutorial's pictures to about 1 mm. **Nobody has measured the real kit.**

| Part of the kit | Where |
|---|---|
| Cover (the square plate with the logo), 94 × 94 mm | its top face 35 mm up; sixteen free slots 3 mm wide, four along each edge, 39.5, 34.2, 28.8 and 23.5 mm from its middle |
| Head, level | 19 to 79 mm up; its face 52 mm wide; the lens 31 mm up and 122 mm ahead |
| Head, at its highest (tilted about 44° up) | 93 mm up |
| Room the head needs | 65 mm round its turning axis (f = 83), up to 95 mm |
| Legs' tops while stepping | 46 to 56 mm up; 65 mm at worst |
| Switches S1 and S2 | in the front opening at about f = 59, between the cover (which ends at f = 47) and the head |
| Free on the main plate | four slots 4 mm wide and 29 mm long, at f = ±74, from 9 to 38 mm each side of the middle. No free screw hole anywhere |
| A post of the kit | on the middle line at f = 76, from the main plate down to the bottom ring |

### The wide camera

- In the kit camera's place on the head's face, on the same ribbon run. The kit's camera becomes a spare.
- **To try on the head:** whether the Module 3's holes meet the face's, and whether a 300 mm ribbon is long enough at both ends of the head's swing. The kit's own Pi 5 ribbon's length is not in its documents.

### The grid

- **Under the head's tab, on the middle line, at about f = 92 and 12 mm below the main plate's top face** (about 100 mm above the floor), looking forward and 30° down.
- **Its view:** from 7.5° to 52.5° below level, 22.5° to each side. The front legs point 36° outward, and their knees stay well to the side of the sensor's middle ray (about 60° when standing): outside the view. The bottom ring ends behind the sensor.
- **Its bracket** hangs from the main plate's two free front slots, in front of the kit's post at f = 76. It holds the 12.7 × 17.8 mm carrier by its two M2 holes on a face tilted 30° down. **It is not drawn yet:** the room under the tab and what the head's own screws take up there are not in the model. It is drawn from a photo of the built head, or with the head on the bench, as part of build part 3.
- **The small board** sits behind it under the main plate, within the 12 cm cable. Its USB cable runs to one of the Pi's four USB sockets, which face the rear.
- **Not on the head,** so no wire crosses the head's two joints.

### The lidar and its plate

The plate is [see-ahead-plate.svg](see-ahead-plate.svg), at 1:1 in millimetres, for the owner's laser cutter and 1/4 inch (6.35 mm) acrylic. Its own middle is the lidar's spinning middle, 14 mm behind the body's middle.

| | |
|---|---|
| Outline | 66 mm front to back, 94 mm side to side, corners rounded at 5 mm. It reaches from f = −47 (the cover's rear edge) to f = +19 |
| Four post holes, 3.4 mm | 16 mm ahead of and behind the plate's middle, 39.5 mm to each side: over the cover's outermost left and right slots |
| Three lidar holes, 2.4 mm, for M2 screws | two of them 8.5 mm behind the plate's middle, 23.4 mm to each side; the third 23.4 mm ahead of it, on the middle line |
| The lidar on it | its socket faces the rear, over the notch; its zero mark points to the robot's right, so the program turns its angles by a quarter turn (a setting) |
| Cable notch | 14 × 8 mm, in the middle of the rear edge |
| Posts | M3, threaded at both ends, **about 40 mm**; a 16 mm screw from under the cover through a slot into each, a 12 mm screw through the plate into its top |
| Stack | cover top 35, posts to 75, plate to 81.4, beam at 108.6 mm above the main plate: about 221 mm above the floor |
| Weight | plate about 46 g, lidar 45 g, posts and screws about 15 g: about 105 g, on a robot of about 2.1 kg |

- **Why it stops at f = +19:** to stay out of the room the head needs, and to leave a finger's room above the two switches.
- **Why 40 mm posts:** the beam must pass over the head's highest point with room for three things: the head's height is good to about 3 mm, a lidar's beam may lean up to 2° (about 5 mm at the head), and the camera's ribbon arches as high as the head. 40 mm leaves about 15 mm. **The length is confirmed after the head is measured** (rows 4 and 10 of the measuring list): the beam's height is to be the head's highest point plus 15 mm.
- **Before any acrylic is cut:** print the drawing on paper at 100 %, check its 50 mm bar with a ruler, and try it on the real cover and the real lidar. The lidar's holes are from its data sheet's drawing (good to 0.2 mm by that drawing; the older LD19's two papers disagree by 1.3 mm on its height). The cover's slots are from the 3D model, and an M3 screw is a tight fit in 3.0 mm.
- **The other mount, not chosen:** an adapter plate flat on the cover, with no posts. The beam is then 69 mm above the main plate: over the legs' tops in a normal step, but the level head hides 13 to 17° to each side of straight ahead. It is 40 mm lower.
- **The USB adapter** is taped under the plate; its cable runs to a USB socket at the rear. The camera's ribbon is led under the plate.

## How each one plugs in

| Part | Into | Level at every pin |
|---|---|---|
| Wide camera | the camera port the kit's camera uses (the tutorial's is `cam0`), by the 22-pin ribbon | the port's own |
| Grid carrier | the small board: 3.3 V, ground, data, clock | 3.3 V. Its other pads (LPn, INT, I2C_RST) stay unwired; they are not 5 V safe |
| Small board | a USB socket of the Pi | USB |
| Lidar | its USB adapter by the kit's 4-wire cable: 5 V, ground, data out at 3.3 V, speed input at 3.3 V | as stated; the adapter's chip is a CP2102 |
| Lidar's adapter | a USB socket of the Pi | USB |

**Free on this robot** (from the tutorial and the model; nobody has looked at the real board):

- **The Pi's four USB sockets,** which face the rear. The pad is on Bluetooth.
- **The Pi's second camera port,** reachable under the cover, about 20 mm from it. A ribbon is fitted before the cover goes on.
- **Twelve servo ports** (2 to 7, 24, 25, 26, 28, 29, 30). Their supply is the servos', through switch S2.
- **One I2C port with 5 V,** the inner row of the ultrasonic sensor's block. It is on bus 1, with the servo boards: not used here.
- **On the Pi's header,** with the older connection board (V1.0, which covers pins 1 to 16): GPIO0, 1, 5 to 13, 16, 19, 20, 21, 24, 25, 26, 3.3 V on pin 17, and five grounds. The newer board (V2.0) covers pins 1 to 20, so the 3.3 V pin goes too. **Neither leaves a 5 V pin.** Which board this robot has is row 2 of the bench table, still open.
- **Never GPIO4,** which is servo power: the Pi's `uart2` and `i2c2` overlays take it by default.

### Power

| | Draw at 5 V | Source |
|---|---|---|
| Grid and its small board | about 0.13 A, 0.16 A at most | the chip's data sheet, plus about 30 mA for the board (not from a data sheet) |
| Lidar, running | 0.29 A | data sheet |
| Lidar, starting | **not known** ("TBD"). Its older twin, the LD19, takes 0.30 A | data sheet |
| **On USB, running** | **about 0.45 A of the 0.6 A** a Pi 5 gives all its USB ports together when it is not on a 5 A supply | |
| Wide camera | up to 0.25 A, in place of the kit camera's own unknown draw | Raspberry Pi's documents |
| **On the Pi's 5 V in all** | **up to about 0.7 A more than today** (3.5 W), on top of the Pi's own 3 to 10 W | |

- **On the bench** the Pi runs from the official 5 A supply, which gives its USB ports 1.6 A. Every trial below runs that way.
- **On the robot's own cells the supply is an open question.** From switch S1 the Pi read 4.42 to 4.43 V in its first minute on 23 December 2026, with nothing extra plugged in, and nobody knows why ([bench-test.md](bench-test.md)). The board's 5 V converter is not documented.
- **This touches a stop rule.** The battery reader measures the cells against the board's 5 V. When that sags, the cells read higher than they are, and the low-cell stop comes late ([design.md](design.md), "Batteries"). Any new load on that 5 V pushes the same way. No rule is changed by this design; the steward was told on 23 December 2026.
- **So: no sensor runs from the robot's own supply until S1 is measured** at rest and under load, and the numbers are in the bench table.
- **Their own 5 V converter?** Probably for the lidar, whose motor is the steadiest load: its 5 V wire can be fed from a small step-down converter on the Pi's pair of cells, with a fuse, while its data line stays on the USB adapter. Decided after S1 is measured, with a design of its own. Raising the Pi's USB limit (`usb_max_current_enable=1`) does not make the supply stronger.

## What it costs the walking loop

The loop runs 50 times a second and never waits for a sensor. One busy Python thread beside it stretched a motion read from 0.43 ms to 5.5 ms on this Pi ([sensors.md](sensors.md)): the walking loop, the web server and the video are threads of one program, and Python lets one of them run at a time. A lidar sends 417 packets a second, which is exactly that kind of work.

**So the reading and parsing run in a second program,** `python3 -m crab.eyes`, with its own Python and its own turn on another of the Pi's four cores.

```
lidar ──USB──┐                    ┌─ a recording, on request (every reading, with its time)
             ├─ crab.eyes ────────┤
grid ──USB───┘  (second program)  └─ one small picture, 10 times a second ──> the web server ──> the page
                                       (one small file, replaced whole)        (reads it as it builds each state message)

camera ──ribbon── the robot program's camera thread, as today ──> /video.mjpg
```

- **Raw first.** The second program keeps every reading as it came: each lidar turn as angles, distances and brightness, each grid frame as 64 distances and 64 status values, each with the time it arrived, on the Pi's own steady clock. The bench command `sense --record` stamps the motion sensor's readings with the same clock, so the two can be joined later. **The walking program itself keeps no motion readings today:** a recording of the body's lean while the robot walks needs a writer of its own, outside the loop (see [Later](#later-each-on-the-owners-word)). A recording is written only when asked for (`--record`).
- **The picture for the phone is made from that:** the grid's 64 squares, and a ring of 120 steps of 3° with the nearest point in each over the last three turns. About 1 kB, ten times a second.
- **It reaches the page through the web server, not through the loop.** The server already adds the pad's and the camera's state to each state message from its own thread. It adds a `see` entry the same way. The controller never touches it.
- **This differs from [sensors.md](sensors.md) on purpose.** Tilt and distance go through `read_feedback()` and the controller, because a walking policy will read them 50 times a second. Nothing reads these pictures in the loop yet. When something does, the loop reads the newest one from memory the two programs share, with no call that can wait: a design of its own.
- **STOP comes through the same web server,** so what the second program can do to that server is bounded by how the picture is handed over. A phone's STOP is a call from the server's loop to the controller and acts on the next update; B on a pad paired to the Pi never passes the server. The coordinator checked this paragraph on 23 December 2026, and its three points are answered here.
  - **No socket and no queue.** The second program writes the picture to one small file on the Pi's memory file system (under `/run`) and replaces it whole (write beside it, then rename). The server reads that file once as it builds each state message, on its own timer. Nothing the second program does can wake the server's loop, and however fast the file is replaced, the server does the same work: one look at the file per state message, and a read and a parse only when it has changed. It never reads more than 4 kB.
  - **The look itself can't wait.** It runs on the loop that carries STOP, so it must return at once whatever lies at that path. A plain open of a named pipe waits until something writes to it, and a link can lead to something slow. So the server opens the path without waiting and without following a link (`os.open` with `O_RDONLY | O_NONBLOCK | O_NOFOLLOW`), goes on only if the opened thing is a plain file, and reads at most 4 kB and one byte more, which tells it the file is too long. Anything else counts as no picture.
  - **Where the file lives is one setting that both programs read.** As services on the Pi it is a folder the service units make under `/run`, which must outlive either of them stopping. Started by hand on the Pi, the user's own folder under `/run/user/`. On another system, such as the Mac the tests and the first bench check run on, that system's temporary folder. The folder is writable by the robot's user only. On the Pi it is never on the SD card: ten writes a second would land there, and `/tmp` is on the card on the older system (Bookworm).
  - **A reading's age comes from its own time, not from the file changing.** A file, unlike a message, stays where it is when its writer stops. So each part of the picture (the grid, the ring) carries the time of its own reading on the Pi's steady clock, and the server works out each part's age from that for every state message, whether or not the file has changed. A part whose age is not between 0 and half a second is sent as having no reading: one that is older, and one whose time lies ahead of the server's clock. A reading stamped with the wall clock in place of the steady one is a real number and would otherwise never grow old: the tile would show the last picture as live after the reader had stopped. A reader program that has stopped, a file left over from before the server restarted, and one sensor that has stopped while the other still writes all end the same way: an empty tile.
  - **Every number is checked before it reaches a phone.** Python reads `NaN`, `Infinity` and `1e999` from JSON and writes them back in a form a phone's own parser refuses; the page then drops every state message while still looking connected, with no fault, no low-cell warning and no new mode on the screen. It needs no attacker: one bad sum in the second program is enough. So the server never passes the file's content on. It builds `see` afresh from the fields it knows and nothing else: each part may be there or not (a sensor that is switched off is left out), a part's list must have its own length (64 or 120), and every entry must be `null` or a real number (`is_number` in `intent.py`, as tilt and distance already do). Text, a nested list or an object in a list fails. A picture that fails, and any error at all while reading the file or building `see`, drops the picture and counts it; it never drops the state message, which goes out with `see` empty.
  - **The same file serves the later reader inside the loop,** which can map it into memory.
  - Tried by nobody yet, the opening flags and the folders included: part 1 builds and measures it.
- **Failing apart.** The second program is a service of its own. If it crashes, hangs or loses a USB plug, the last file stays where it is and its readings grow old, and after half a second the page shows empty tiles. The robot program doesn't start it, wait for it or restart it.

| | Added in the robot program | Elsewhere |
|---|---|---|
| Second program not running (the default) | nothing; `see` is `null` | nothing |
| Grid and lidar running | one look at a small file as each state message is built, ten times a second for each phone, and a parse of about 1 kB when it has changed: tens of microseconds (an estimate) | the second program's own work, on another core: 417 packets and 15 frames a second |
| Wide camera in place of the kit's | a 16:9 picture of about the same number of pixels, encoded by the camera's own threads as today | the Pi's image chip scales the larger sensor mode |

**How it is measured on the Pi,** with the loop's own timing line (`time_loop = true`, [sensors.md](sensors.md)) and always **with a phone connected and the real camera's video playing:**

1. One minute with the second program stopped.
2. One minute with it running on both sensors.
3. Pass: the loop's mean work time up by less than 0.2 ms, no more late updates than without, and the video's frame rate unchanged. The second program's share of a core is read from `top` beside it.
4. The same pair with the kit's camera, then the wide one.

Part 1 of the build runs the same pair with pretend readings at the real rates. Parts 3 and 4 each run it again with their real sensor, since a real USB device's work differs from a pretend one's.

## What the driver sees

The same rules as for tilt and distance: fixed boxes, so that nothing on the page moves when a reading changes; no colour that warns; a reading that is missing says so.

- **The video** is 16:9 with the wide camera. On a phone held upright the video box changes shape; a test checks that STOP stays where it is.
- **A square tile for the grid,** beside the round level dial. Eight rows of eight squares: the bottom row is the floor nearest the body, the top row the farthest. The nearer a reading, the stronger its square. A flat floor shows as an even fade from bottom to top; something standing on it shows as a stronger patch; a square with no reading is empty.

```
 far    · · · · · · · ·      · faint: far, or the floor at a flat angle
        · · · · · ▒ · ·      ▒ ▓ █ stronger: nearer
        ░ ░ ░ ░ ░ ▓ ░ ░        (blank): no reading. Not "clear", not "a drop"
        ░ ░ ░ ░ ░ ▓ ░ ░
        ▒ ▒ ▒   ▒ ▓ ▒ ▒
        ▒ ▒ ▒ ▒ ▒ ▒ ▒ ▒
        ▓ ▓ ▓ ▓ ▓ ▓ ▓ ▓
 near   █ █ █ █ █ █ █ █      floor ahead · 17 to 85 cm
```

- **A round tile for the lidar:** the robot's outline in the middle, ahead at the top, rings at 0.5, 1 and 2 m, a dot for each of the 120 steps that has a point within 2 m.

```
            ahead
        ·············
       ·      2 m    ·
       ·    ·····     ·
       ·   · ⬡ ·   ·
       ·    ·····  ·
        ·············        all round · one height (22 cm)
```

| Picture | Sensor switched off, or program older | Sensor missing | Reading stale | Reading that can't be trusted |
|---|---|---|---|---|
| Video | as today | as today: the page says there is no camera | as today: the picture stops, and the page shows it | nothing is judged |
| Grid tile | hidden | an empty tile with `–` | half a second without a new frame: an empty tile with `–` | a square the sensor itself marks as doubtful (any status but "valid") is left empty |
| Lidar tile | hidden | an empty ring with `–` | half a second without a new turn: an empty ring with `–` | the points are shown as they are. A leaning body shows the floor as a wall; the app's help says so |

- **The state message gains one entry,** added by the web server: `"see": {"grid": {"age": 0.07, "mm": [64 numbers, null where no valid reading]}, "ring": {"age": 0.12, "mm": [120 numbers, null where no point]}}`. A part is left out when its sensor is switched off, and `see` is `null` when the second program sends nothing. An older page ignores it; a newer page with an older program hides both tiles.
- **Also possible later from the same readings:** the grid compared with the flat floor it expects ("as the floor", "higher", "no reading"), which needs the body's lean; the lidar's points with the floor taken out.

## Display only

No stop rule, speed limit or refusal reads these values. They never reach the controller. A test checks that the robot stands, walks and sits the same whatever `see` holds.

Before anything acts on one of these readings, all of this would have to be true:

1. **A table of every input state against every robot mode** is shown first and reviewed, as for any stop or battery rule, and the owner says yes.
2. **What the reading can't see is written into the rule.** The grid does not see the spots where the feet land, and the lidar sees nothing lower than 22 cm. A guard for drops needs sensors that cover the feet's spots.
3. **"No reading" has a meaning the owner chose.** Treating it as a drop stops the robot on every black mat; treating it as floor walks it off a table.
4. **The body's lean at the instant of each reading is known,** from the motion sensor's raw values and not the screen's average, and a later walk's recording, made with the motion sensor on, shows how far it swings.
5. **The miss rate is measured on the owner's own floors:** how often a real edge gives a reading that looks like floor, and how often plain floor looks like an edge, per hour of walking.
6. **The time from a thing appearing to the robot standing still is measured.** At 0.2 m/s every 0.1 s is 2 cm. The grid's frame is 67 ms old when it arrives.
7. **The reading reaches the loop without a call that can wait** (the picture file, mapped into memory), every number in it is checked there too, and the loop's timing is measured again with it.
8. **The owner asks for it.**

## Bench trials before any build

One throwaway trial per part, each with the Pi alone on its USB supply, the robot program stopped or on a pretend body, and switch S2 off. They need the parts, so they follow the order. Their scripts go into the shared notes' `bench-scripts` folder, not into the program.

**Every pass limit is first tried against its fault,** as `CLAUDE.md` asks: before a limit is written down, the fault it is meant to catch is made on purpose, and the check must fail.

| Trial | What is tried | What it settles |
|---|---|---|
| **A. Wide camera** | plugged into the free camera port. Which sensor mode today's request picks; the width of the picture, from a ruler 1 m away, with today's settings and with the full mode at 16:9; pictures a second and the encoder's share of the Pi at both; focus fixed at 1 m | that the swap needs the code change, and what it costs |
| | on the head, unpowered: do the holes meet, and is the ribbon long enough at both ends of the swing | the mount |
| **B. Grid** | carrier, small board and Adafruit's example: do frames arrive over USB; seconds to start; frames a second; frames lost in 10 minutes | the reader |
| | on a stand 100 mm above the floor, tilted 30° down, on each floor of the home (hard, rug, the darkest mat), in a dim room and by a bright window: which rows answer, and to what distance | **the floor range, which decides L5CX or L8CX.** Pass: the floor answers at least 44 cm ahead of where the body's middle would be |
| | the same at 20°, 40° and 50° down, and from 90 and 110 mm up | **the tilt.** 30° was taken from the sums and never compared; a steeper one wins if the far rows give no reading. The bracket is drawn only after this |
| | a 3 cm block at 30 and at 50 cm; a table's edge or a stair going down; a patch of sun; 15 minutes of warming up | what a thing, an edge and sunlight look like in the 64 numbers and their status |
| | the kit camera's picture with the sensor on, then off | whether its light shows in the video |
| **C. Lidar** | with everything unpowered, a multimeter from the adapter's speed pin to ground. Then plugged in through the meter: does the motor spin at once; the highest current at start, and the current running. The meter may read a motor's first rush low | how it can be stopped, and what it draws |
| | packets in 10 minutes and how many fail their check; points per turn; turns a second; a plain Python reader's share of a core | the reader |
| | on a stand 221 mm high: tilted 2°, 3° and 5° towards the floor; a glass door, a mirror, black furniture, a chair's legs at 1, 2 and 3 m | what leaning and the home's own surfaces do to the picture |
| | with the grid running 20 cm away, then off: points that change | whether the two disturb each other. One user's lidar of this kind was disturbed by this sensor's light |
| **D. Together** | all three, a phone connected and the video playing, through a start and ten minutes: the meter's highest current on each USB lead, the Pi's supply voltage and `vcgencmd get_throttled` | whether the robot's own supply could carry them. Pass: the two highest currents add to less than 0.6 A, the most the Pi gives its USB ports there. The bench supply gives 1.6 A, so a run that merely works on it proves nothing |
| | once more on a plain 3 A supply, on which the Pi holds its USB ports to 0.6 A itself | the same limit, enforced for real. That supply was itself too weak for a moment at two starts ([bench-test.md](bench-test.md)), so a low-voltage flag there is not by itself the sensors' doing |

## The build, in parts

Each part is one session, on its own branch, started on the owner's word. For every part: read `CLAUDE.md` first; tests through the rig lock on the owner's Mac; commit and push at each passing milestone; timing tests on simulated time; at least one test reads a recording made by the real part; nothing on the Pi without asking the bench sitting's session; only open-source libraries; draft pull request, CI Auto-fix, `/architect:review quick` before it is marked ready; the owner merges.

**None of the four starts before the robot has walked.** `CLAUDE.md` says: "Add nothing that only a simulator can check until bench steps 1b to 11 have reported back." Part 1 is fed pretend readings only, and the owner chose on 23 December 2026 to keep the rule for it: "Wait, trials only". So the order is: the bench trials when the parts arrive, which are not builds; then, once bench steps 1b to 11 have reported back, part 1, and part 2 if trial A is done; then parts 3 and 4 from part 1's branch, each after its own trial.

### Part 1: the second program and the two tiles, with pretend readings

- **Starts from:** the branch of [sensors.md](sensors.md)'s part 1 (olinesn/crab-robot#32) if it has not merged, since the page's fixed boxes come from there; otherwise `main`.
- **Goal:** a reading travels from a source in the second program to a tile on the phone, and a recording can be written. No real sensor.
- **Files:** `code/crab/eyes/`, new (the program, the sources' common shape, the raw frames and the recording, the picture maker, pretend sources at the real rates, the picture file's writer); `code/crab/server.py` (reading and checking the picture file, the `see` entry, the half-second rule); `code/web/` and `code/tests/js/` (the two tiles); the robot file (`[sensors.grid]` and `[sensors.lidar]`, off by default, with each sensor's place and angle in the body's frame); a service file for the second program in `setup_pi.sh`, and the folder for the picture file in both units; the setting for that file's place, with its three defaults; `software.md`.
- **Tests:** the walk is the same whatever the picture file holds: nonsense, numbers that are not numbers (`NaN`, `Infinity`, `1e999`), lists of the wrong length, deeply nested brackets, a file replaced as fast as it can be, no file. For each of those, the state messages keep arriving, every one of them parses with a strict parser (the JS tests' own `JSON.parse`), and a bad picture is dropped and counted. The same when reading the file or building `see` raises an error of any kind. When the path is a named pipe, a folder, a link or a file of several megabytes, the look returns at once and the picture counts as missing. With one sensor switched off, the other's part still arrives. When the writer stops and its last file remains, and when one source stops while the other keeps writing, the stopped part is sent as having no reading after half a second. A picture stamped with the wall clock (`time.time()`) counts as no reading. On simulated time: with the file being replaced without pause, the server looks at it once per state message and no more, and nothing but that one look can come between a STOP's arrival and the call to the controller. `see` has the shapes above; stale after half a second, on a simulated clock; STOP's place is the same for every picture; the recording reads back.
- **Bench check:** the owner reads both tiles on a phone, from the Mac. On the Pi: the loop's timing pair, second program off and then on with pretend readings at the real rates, a phone connected and the video playing. And STOP timed for real, once with the file being replaced without pause and once without, against "the next update, 20 ms" in [design.md](design.md).

### Part 2: the wide camera

- **Starts from:** `main`.
- **Goal:** the whole width of the wide camera on the phone, at a known cost.
- **Files:** `code/crab/camera.py` (sensor mode, shape of the picture and focus as settings; `check` prints the mode in use); the robot file's `[camera]`; the page's video box; tests.
- **Bench check:** trial A, then the ruler at 1 m on the finished code: pass at 95° across or more. The loop's timing pair with the kit's camera and with the wide one.

### Part 3: the grid

- **Goal:** the real grid in its tile, from under the head.
- **Files:** the few lines for the small board, under `code/firmware/grid/` (Adafruit's example as the base, with a version, a frame counter and a check sum added: it has none); how to put CircuitPython and the library on the board, in `software.md`; the grid's source in `code/crab/eyes/`; the bracket's drawing; the row for the start-up file in [roadmap.md](roadmap.md) is already there.
- **Tests:** frames with a wrong check sum, a gap in the counter or an unknown version are dropped and counted; a recording from the real sensor gives the distances the bench wrote down.
- **Bench check:** trial B's rows again on the finished code; the loop's timing pair with the real grid running, a phone connected and the video playing; the bracket tried in paper first.

### Part 4: the lidar

- **Goal:** the real ring in its tile, and the plate.
- **Files:** the lidar's source in `code/crab/eyes/` (the 47-byte packet: two fixed bytes, speed, start angle, twelve points of distance and brightness, end angle, time, check byte; angles turned from the lidar's clockwise count into the body's frame); tests.
- **Tests:** the worked example in the maker's manual gives its printed check byte; packets cut in the middle, with a wrong check byte or with noise between them are dropped and counted; a recording from the real lidar gives a wall at the taped distance.
- **Bench check:** trial C's rows on the finished code; the loop's timing pair with the real lidar running, a phone connected and the video playing; the plate in paper, then in acrylic.

### Later, each on the owner's word

- **The parts go onto the robot** after its first walk (bench step 11) with nothing added, and after S1 is measured.
- **A recording of the motion readings while the robot walks,** written outside the loop, with the same clock. Without it nobody learns how far the body leans.
- **The body's lean joined to the readings,** and from it the grid against the flat floor and the lidar without its floor points.
- **A second camera fixed on the body,** on the free camera port, looking down at the front feet: the feet's landing spots are in the wide camera's picture only while the head looks down. It costs a second video stream.
- **Two more grids turned outward,** for the spots where the feet land.
- **A guard** that acts on a reading: its table first (see ["Display only"](#display-only)).
- **A map** from the lidar, for a robot that finds its own way.
- **The depth camera,** with the stairs.

## When it reaches `main` and the Pi

As for tilt and distance ([sensors.md](sensors.md)): both sensors are off in the robot file; the code may be in `~/crab-robot`, switched off, only after bench steps 1i and 1j have passed; until then the copies to the Pi leave these pull requests out. The trials and bench checks run from a second folder on the Pi with a pretend body and S2 off.

## Not decided, not known, not measured

- **Which camera the owner already has** (the Amazon listing B092Z9M5V3 could not be opened; the wide one is bought anyway), and **which small board.**
- **Whether anything covers the Pi's camera sockets** on this robot, such as a cooler. The free connectors here are read from the tutorial and the model; nobody has looked at the real board.
- **The real kit.** Every height here is from the 3D model. To measure once the body and the head are built: the plates' thickness; the cover's hole square (86 mm) and slot widths (3.0 and 4.0 mm); the head's top, level and at its highest (79 and 93 mm above the main plate); the lens's height (31 mm); the highest a knee comes while a foot is lifted (46 to 56 mm, 65 at worst); the main plate above the floor when standing (112 mm); how far the head really tilts; where the camera's ribbon runs with the cover on; the finger's room above the switches; the robot's weight with its cells (about 2.1 kg, from one buyer's review).
- **The room under the head's tab** for the grid's bracket.
- **Which connection board this robot has** (V1.0 or V2.0). Nothing here depends on it.
- **How far the grid sees a floor at a flat angle.** The data sheet's ranges are for a target square on; the 50 to 65 cm here is worked out from them. No published test at such angles was found.
- **The STL-19P's start current,** whether its motor can be stopped, and its own development manual.
- **How far the body leans while walking.**
- **Whether the lidar and the grid disturb each other,** and whether the grid's light shows in the video.
- **The supply on S1,** and so whether the sensors need their own 5 V converter.
- **What two video settings cost the Pi:** no measured figure for JPEG encoding on a Pi 5 was found.
- **Whether a RealSense D405 installs on this system,** and whether an Orbbec Gemini runs without its closed filters. Both wait for the stairs.

## Facts, and where they come from

Researched on 23 December 2026 by four research leads with reader helpers; every source was read that day. The full files, with each fact marked as read in the source, worked out or from memory, are in the sessions' shared notes folder (outside this repository): `see-ahead-facts-lidar.md`, `-tof.md`, `-cameras.md`, `-body.md`, `-prices.md`, and the sums in `bench-scripts/see_ahead_geom.py`. Nothing was copied from Freenove's code or drawings.

| Fact | Source |
|---|---|
| The first build stands with the belly 45 mm clear; hips about 66 mm up; the feet about 131 mm from their hips | [calibration.md](calibration.md), finding 1; the hip's height from the 3D model (46.3 mm below the main plate's top, bottom ring 65 mm below) |
| Front feet rest 182 mm ahead and 132 mm to the side, land 217 mm ahead in a full stride, never past 232 mm; top speeds 115, 159, 205 mm/s; a knee's axis reaches 145 mm above the floor | worked out from the robot file (`see_ahead_geom.py`) |
| Plates 5 mm acrylic; main plate 190 × 174 mm; cover 94 × 94 mm, 30 mm above the main plate; its slots; the head's sizes, axes and highest point; the legs' tops; the switches' place; the free slots | Freenove's 3D model as published in github.com/MattiaGrigoli/autonomous_hexapod (commit 95cf468), shared there with Freenove's written permission and not under that project's own licence; checked against Freenove's Tutorial.pdf (their commit b7d228c), pages 7, 57 to 74 |
| The board's connectors, the connection board's two versions, which GPIO pins the kit uses | Tutorial.pdf pages 5, 8, 42, 43, 75; the kit's server code, read for facts only |
| Pi 5: 600 mA for all USB ports unless the supply gives 5 A, then 1.6 A; fed through the header it assumes 3 A; the low-voltage warning at 4.63 V; the extra I2C and UART overlays and their pins | Raspberry Pi's documentation (github.com/raspberrypi/documentation, commit 691dd27); its white paper "USB Power Delivery on Raspberry Pi 5" (RP-009856-WP-1); the overlays' README (21 December 2026) |
| The S1 supply at 4.42 to 4.43 V; the cells read high when the 5 V sags | [bench-test.md](bench-test.md), [design.md](design.md) |
| Camera Module 3 Wide: view, modes, size, focus, ribbon | Raspberry Pi's camera documentation, product brief (RP-008151-DS-1) and the wide version's drawing; the modes from the kernel's `imx708.c` (rpi-6.12.y) |
| Today's settings would pick the cropped mode: about 63° across | worked out from `code/crab/camera.py` and picamera2's source and manual (RP-008156-DS-8); not tried |
| A Pi 5 encodes JPEG in software; two cameras from one program | the picamera2 manual, sections 2.5 and 8.7 |
| The kit's camera is an OV5647 on a "Rev 1.3" board; its view is not in Freenove's documents (54° × 41° is Arducam's figure for the same sensor's standard lens) | Freenove's online tutorial (parts list, module test); Arducam's documentation |
| VL53L5CX, L7CX, L8CX: views, ranges, supplies, currents, status values, start-up | ST's data sheets DS13754 rev 13, DS13865 rev 8, DS14161 rev 12; user manuals UM2884, UM3038, UM3109 |
| The start-up file: 86,016 bytes; BSD-3-Clause in ST's GitHub projects; SLA0081 over one st.com download; how Zephyr and Adafruit treat it | github.com/STMicroelectronics/x-cube-tof1 (c12709c) and stm32-vl53l5cx (1e6b8b3), their licence files and `*_buffers.h`; a public copy of X-CUBE-TOF1 v3.3's `Package_License.md`; zephyrproject-rtos/hal_st; adafruit/Adafruit_CircuitPython_VL53L5CX 1.1.0 |
| Adafruit's example that sends 8×8 frames over USB, MIT, with no counter or check sum | the same Adafruit repository, `examples/vl53l5cx_webserial.py` |
| Pololu's carriers: sizes, pads, "SDA and SCL follow VIN", wires under 8 cm for the L8CX | pololu.com/product/3417 and 3419 |
| A grey floor at a flat angle: range times the square root of the angle's sine | an estimate of this design's research, not a source. ST's staff expect a floor to answer far less than an upright thing (community.st.com, April 2022) |
| Black vinyl gave an L5CX 19 to 34 % valid readings; a halogen lamp beside it rejected almost 45 %; readings settle after 15 minutes | Caroleo, Albini, Maiolino, *Sensors* 2026, 26, 1639 |
| Eight VL53L5CX on a large four-legged robot gave a height map good for steps of 9 to 17 cm | arxiv.org/abs/2609.31008 |
| STL-19P and RPLIDAR C1: every row of the table | the STL-19P data sheet V1.0 (28 September 2023, on Waveshare's server); the C1 data sheet v1.1 and user manual |
| STL-19P: where its holes lie round its spinning middle, its zero direction, and that a signal on its speed pin starts and stops the motor | the same data sheet, sections 5.1, 5.5 and 3.2, read again from its drawings after the review of this note |
| The LD19 is discontinued; the D500 kit holds the STL-19P | waveshare.com/dtof-lidar-ld19.htm, waveshare.com/d500-lidar-kit.htm, dfrobot.com/product-2610.html |
| The LDROBOT packet: 47 bytes, 12 points, a check byte; the manual's example gives the printed check byte when worked through | the LD19 Development Manual V2.3 (on Elecrow's server). That the STL-19P sends the same packet: two library projects (kaiaai/lds2d, kaiaai/LDS) and one builder's notes, not its own manual |
| What a flat slice misses; glass only nearly square on; a small hexapod's maps scored 1.33 times worse than a tracked robot's with the same lidar, at 7 mm/s | arxiv.org/abs/1805.12338; arxiv.org/abs/2212.08633; *Sensors* 2024, 24(2), 639 |
| A user's 905 nm lidar was disturbed by an L5CX's light | community.st.com, "VL53L5CX emitter 940nm light" (2022) |
| Depth cameras: prices, nearest distances, what the Pi must load | each maker's data sheet and store; the licence and firmware notes in luxonis/depthai-core, orbbec/OrbbecSDK_v2, realsenseai/librealsense, ArduCAM/Arducam_tof_camera; Luxonis's own forum posts on its closed firmware |
| The Berkeley hexapod: an L515 and a T265, 30° down, 37 cm high | arxiv.org/abs/2412.10628 |
| Prices and stock | each shop's page, 23 December 2026, 12:20 to 1:12 PM Eastern. RobotShop, Seeed and Digi-Key refused a second look; Amazon was never opened |
