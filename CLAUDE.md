# Crab robot: notes for Claude sessions

A Freenove Big Hexapod kit (FNK0052) on a Raspberry Pi 5, driven with an Xbox pad and a phone app. Start with [README.md](README.md). The later features, to be added at a slower pace, are in [roadmap.md](roadmap.md): don't start them unasked.

## Where it stands

- **As of 23 December 2026 this program has never moved the robot.** On that day a loose servo got power for the first time, and didn't move, cause open: step 1i in [bench-test.md](bench-test.md) says what to measure before the next try. The Pi runs from USB only until its low supply on S1 is measured. The tests, on a simulated robot, pass on the robot's own Pi too, and `check` has read its chips there. Update this line when that changes.
- **Next is step 1i in [bench-test.md](bench-test.md):** why the first servo doesn't move, by the checks listed there, in their order. No servo gets power before them. Also left before the legs: the iPhone (1e), the ultrasonic sensor against a tape measure (1d), the Pi's supply on S1, the head (1j). The legs go on in the week of 28 December at the earliest. After that, step 4: it needs the kit built and calibrated. On 22 December 2026 the Pi got `main` at 018434d, its setup script was run again, and then it got the code of olinesn/crab-robot#23 (a returning pad waits until its stick is let go). **Before step 4, copy any newer fix to the Pi** (how: "On the Pi" in that file). The owner does the steps in person and brings back the "Numbers to bring back" table.
- This robot's own settings live on the Pi in `local.toml` and `calibration.json`. `code/deploy.sh` copies code changes there without touching them, and restarts the robot program only when given `--restart`.
- The repository is public on GitHub (`olinesn/crab-robot`), so anyone can read what is pushed.

## Rules for this repository

- **Anything that moves the robot waits for the owner's "go" in chat**, with the robot on a box or on clear floor and their hand near switch S2. Two things move it:
  - **Powering the servos:** `pose`, `joint`, Stand up in the app, a pad.
  - **Stopping or restarting the robot program once it is switched on** (bench step 9). A standing robot then sits down and goes limp. `code/deploy.sh --restart` does that, and bench commands such as `check` need the program stopped, so from step 9 on these wait for the go too.
- **Reading logs and running the tests never need a go-ahead.** Neither does copying or checking while the program is still switched off.
- **Over ssh to the Pi** (the owner agreed on 22 December 2026, and gives the address): a session may copy files and read logs on its own. Everything under the first rule still waits for the go.
- **Add nothing that only a simulator can check** until bench steps 1b to 11 have reported back.
- **Before building anything new:** ask what is assembled and powered, test first what needs no robot, show the design in a few lines, and offer `/architect:review` before the first file.
- **Before a pull request is marked ready,** the session that wrote it runs `/architect:review quick` with that pull request as its focus (it can run while CI does). It answers every finding and writes in the pull request's "Checks run" that the review ran. The owner asked for this on 22 December 2026. The owner merges; sessions never do.
- **Tests** take under a minute and need no robot. From `code/`:
  `uv run --no-project --python 3.11 --with pytest --with aiohttp --with pillow --with hypothesis python -m pytest -q`
  Without `--with hypothesis` the random-input tests are skipped. On the owner's Mac a full run goes through the rig lock, in the background. A single test file may skip the lock: end that command with `# rig: skip one small test file, not LUCID`.
  The phone app's own tests: `node --test tests/js/`. A fix adds a test that fails before it; new behaviour comes with a test.
- **All code the robot needs is to be open source and shareable.** The owner, 23 December 2026: "In the future, I want all necessary code to be open source and shareable." So: choose only libraries and tools that anyone may use, change and pass on, and check the licence before building on one. Never add a step that can only be done with Freenove's code or a closed program without saying so. What still falls short is listed in [roadmap.md](roadmap.md).
- **Freenove's code is CC BY-NC-SA 3.0,** which forbids commercial use, so it isn't open source. Read facts from it; never copy it. This repository is Apache-2.0. The reference servo angles in `code/tests/data/` are a hand copy of the kit's formulas, checked for real only by bench steps 4, 5 and 8.

## How the work is split

The owner adopted this on 22 December 2026. Models and efforts follow the owner's model guide (the architect plugin's `model-guide.md`).

| Work | Where | Model and effort |
|---|---|---|
| Bench bring-up: read the owner's step results, change settings, fix bugs with tests, copy to the Pi | one fresh session per bench sitting (step 1b is one; steps 2 to 16 are at least one more) | Opus at Extra |
| A bench problem still open after two or three tries | that session steps up for the one problem | Fable at High |
| Small edits, doc updates, reading logs, running tests | helpers inside the session | Sonnet at Medium |
| A later feature: research | helpers | Opus at High lead, Sonnet at Medium readers |
| A later feature: design, then `/architect:review deep` | a short fresh session | Fable at High |
| A later feature: build | one fresh session per separable part, each on its own branch | Opus at Extra |
| Tests, red-team, fuzz | helpers or sessions | Opus at High |
| CI and pull request upkeep, status checks | a light session | Sonnet at Medium |

- **A steward session (Sonnet at Medium) keeps this repository's status, CI and pull request upkeep.** Working sessions send it their milestones, and one line when they stop to wait for the owner.
- **Start fresh at each phase, and at each bench sitting.** A sitting ends by committing the filled rows of the "Numbers to bring back" table, so the next session starts from the repository.
- **A fix that needs something only another open pull request has** (its CI, for example) starts from that pull request's branch, not from `main`: from `main` it would run without it. Say the same in a brief for another session.
- **"Done" must be checkable:** the tests pass, the bench table has its numbers, and a review ran at plan time and before done.
- **A check at the bench is tried against its fault first:** before its pass limit is written down, put the fault it is meant to catch into the leg maths and see that the check would fail. On 23 December 2026 a ruler check in [calibration.md](calibration.md) was said to show servos that turn too far, and at its pose a 10 % fault moved a foot by under 2 mm.

## History

Split on 22 December 2026 from the `crab-robot/` folder of the owner's third-hand repository (branch `claude/robot-xbox-mobile-control-d57922` there). That old copy is no longer the working copy; the owner chose to delete it once the session that made it is archived.
