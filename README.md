# Crab robot

A Freenove Big Hexapod kit (FNK0052) on a Raspberry Pi 5, driven with an Xbox controller and from a phone. The phone app is a web page the robot serves itself, so it runs on iPhone and Android with nothing to install.

**Where it stands (22 December 2026):** the software is written and passes its tests on a simulated robot. It has not run on the real robot yet. The first power-up is [bench-test.md](bench-test.md); its first steps need only the Pi, the pad and a phone.

<img src="app-walking.jpg" width="300" alt="The phone app driving the simulated robot: video on top, the legs drawn mid-step, STOP, two touch sticks">

- [design.md](design.md): how it connects, the controls, how the walk works, what stops the robot, batteries
- [software.md](software.md): what the code does, how to run it with or without a robot, pairing the pad, what is tested
- [bench-test.md](bench-test.md): first power-up checklist for the real robot
- [calibration.md](calibration.md): a design, not built yet, for calibrating the legs with this program alone
- [see-ahead.md](see-ahead.md): a design, not built yet, for the sensors that let the robot see ahead: a wide camera, a grid of distances and a lidar
- [roadmap.md](roadmap.md): the later features (bigger body, crab legs, claws, force feedback, stairs by AI, MicroDuck, Steam controller and headset, more sensors) and what each one needs
- [CLAUDE.md](CLAUDE.md): notes for Claude sessions working here, and how the work is split across models
- [code/](code/): `crab/` (runs on the Pi), `web/` (the phone app), `config/` (the robot as one file), `tests/`, `setup_pi.sh` (once, on the Pi), `deploy.sh` (copies changes to the Pi)

Copyright 2026 olinesn. Licensed under the Apache License, Version 2.0: see [LICENSE](LICENSE). Nothing here is copied from Freenove's code, which is CC BY-NC-SA 3.0; only facts about the kit were read from it.
