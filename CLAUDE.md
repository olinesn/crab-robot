# Crab robot: notes for Claude sessions

A Freenove Big Hexapod kit (FNK0052) on a Raspberry Pi 5, driven with an Xbox pad and a phone app. Start with [README.md](README.md). The later features, to be added at a slower pace, are in [roadmap.md](roadmap.md): don't start them unasked.

## Where it stands

- **As of 22 December 2026 nothing has run on a Pi or on the robot.** All tests are on a simulated robot. Update this line when that changes.
- **Next is [bench-test.md](bench-test.md), from step 1b**, which needs only the Pi, the pad and the phones. The owner does the steps in person and brings back the "Numbers to bring back" table.
- This robot's own settings live on the Pi in `local.toml` and `calibration.json`. `code/deploy.sh` copies code changes there without touching them.

## Rules for this repository

- **Anything that powers the servos waits for the owner's "go" in chat**, with the robot on a box and their hand near switch S2. Commands that move nothing (`check`, `deploy.sh`, logs, tests) need no go-ahead.
- **Over ssh to the Pi:** the owner gives the address. A session may copy code, read the log and run `python3 -m crab check` by itself. The rule above still holds.
- **Add nothing that only a simulator can check** until bench steps 1b to 11 have reported back.
- **Before building anything new:** ask what is assembled and powered, test first what needs no robot, show the design in a few lines, and offer `/architect:review` before the first file.
- **Tests** take about 15 seconds and need no robot. From `code/`:
  `uv run --no-project --python 3.11 --with pytest --with aiohttp --with pillow python -m pytest -q`
  The phone app's own tests: `node --test tests/js/`. A fix adds a test that fails before it; new behaviour comes with a test.
- **Freenove's code is CC BY-NC-SA 3.0.** Read facts from it; never copy it. This repository is Apache-2.0. The reference servo angles in `code/tests/data/` are a hand copy of the kit's formulas, checked for real only by bench steps 4, 5 and 8.

## How the work is split

The owner adopted this on 22 December 2026. Models and efforts follow the owner's model guide (the architect plugin's `model-guide.md`).

| Work | Where | Model and effort |
|---|---|---|
| Bench bring-up: read the owner's step results, change settings, fix bugs with tests, copy to the Pi | one fresh session for the bench phase | Opus at Extra |
| A bench problem still open after two or three tries | that session steps up for the one problem | Fable at High |
| Small edits, doc updates, reading logs, running tests | helpers inside the session | Sonnet at Medium |
| A later feature: research | helpers | Opus at High lead, Sonnet at Medium readers |
| A later feature: design, then `/architect:review deep` | a short fresh session | Fable at High |
| A later feature: build | one fresh session per separable part, each on its own branch | Opus at Extra |
| Tests, red-team, fuzz | helpers or sessions | Opus at High |
| CI and pull request upkeep, status checks | a light session | Sonnet at Medium |

- **Start fresh at each phase.** The session that built the first version ran long and large; the guides here and these notes replace its memory.
- **"Done" must be checkable:** the tests pass, the bench table has its numbers, and a review ran at plan time and before done.

## History

Split on 22 December 2026 from the `crab-robot/` folder of the owner's third-hand repository (branch `claude/robot-xbox-mobile-control-d57922` there), which is no longer the working copy.
