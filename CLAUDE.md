# Crab robot: notes for Claude sessions

A Freenove Big Hexapod kit (FNK0052) on a Raspberry Pi 5, driven with an Xbox pad and a phone app. Start with [README.md](README.md). The later features, to be added at a slower pace, are in [roadmap.md](roadmap.md): don't start them unasked.

## Where it stands

- **As of 22 December 2026 nothing has run on a Pi or on the robot.** All tests are on a simulated robot. Update this line when that changes.
- **Next is [bench-test.md](bench-test.md), from step 1b**, which needs only the Pi, the pad and the phones. The owner does the steps in person and brings back the "Numbers to bring back" table.
- This robot's own settings live on the Pi in `local.toml` and `calibration.json`. `code/deploy.sh` copies code changes there without touching them.
- The repository is private on GitHub (`olinesn/crab-robot`). Whether and when to make it public is the owner's to decide.

## Rules for this repository

- **Anything that moves the robot waits for the owner's "go" in chat**, with the robot on a box or on clear floor and their hand near switch S2. Two things move it:
  - **Powering the servos:** `pose`, `joint`, Stand up in the app, a pad.
  - **Stopping or restarting the robot program once it is switched on** (bench step 9). A standing robot then sits down and goes limp. `code/deploy.sh` restarts the program, and bench commands such as `check` need it stopped, so from step 9 on these wait for the go too.
- **Reading logs and running the tests never need a go-ahead.** Neither does copying or checking while the program is still switched off.
- **Over ssh to the Pi** (the owner agreed on 22 December 2026, and gives the address): a session may copy files and read logs on its own. Everything under the first rule still waits for the go.
- **Add nothing that only a simulator can check** until bench steps 1b to 11 have reported back. The list under "Open before the robot program is switched on" is the exception.
- **Before building anything new:** ask what is assembled and powered, test first what needs no robot, show the design in a few lines, and offer `/architect:review` before the first file.
- **Tests** take about 15 seconds and need no robot. From `code/`:
  `uv run --no-project --python 3.11 --with pytest --with aiohttp --with pillow python -m pytest -q`
  On the owner's Mac a hook refuses that command unless it ends with `# rig: skip quick unit tests, about 15 s, not LUCID`.
  The phone app's own tests: `node --test tests/js/`. A fix adds a test that fails before it; new behaviour comes with a test.
- **Freenove's code is CC BY-NC-SA 3.0.** Read facts from it; never copy it. This repository is Apache-2.0. The reference servo angles in `code/tests/data/` are a hand copy of the kit's formulas, checked for real only by bench steps 4, 5 and 8.

## Open before the robot program is switched on (bench step 9)

Found by a review on 22 December 2026. Each needs a test that fails first. Remove an entry when it is done.

1. **`code/deploy.sh` must not restart a standing robot.** Today it restarts the program whenever that is switched on. Restart only when the robot reports "resting", or only when asked with a flag.
2. **A lost battery reading must warn, then sit** (the owner's choice). Banner, beep and rumble at once. If the reading stays missing for about 10 seconds, the robot sits down and won't stand until it can read the cells again. Today it carries on with only a "battery unread" label, and `test_an_unreadable_battery_does_not_stop_it` holds that old behaviour. Add the new row to "What stops the robot" in `design.md`.
3. **The tests must not read the robot's own `local.toml` and `calibration.json`.** On the Pi they would: the bench commands' tests load them, and the whole-program test would meet the PIN. Once that is fixed, add `python3-pytest` to `code/setup_pi.sh` and a `python3 -m pytest -q` line to bench step 1b, so the Pi's own web library is tested on the Pi.

## Open at any time

**CI, through a draft pull request** (a Sonnet session at Medium; not started as of 22 December 2026). One file, `.github/workflows/tests.yml`, and nothing under `code/` or in the docs except removing this entry:
- Run on pull requests and on pushes to `main`, on Linux runners only.
- Three jobs run the Python suite from `code/`:
  1. **bookworm:** inside the `debian:bookworm` container with Debian's own `python3`, `python3-aiohttp`, `python3-pytest`, `python3-pil` and `rsync`, then `python3 -m pytest -q`. This is what Raspberry Pi OS Bookworm gives the Pi.
  2. **trixie:** the same inside `debian:trixie`.
  3. **current:** on the runner, a current Python with the newest `pytest`, `aiohttp` and `pillow` from PyPI, and Node.js (a current LTS).
- Each job prints its Python, aiohttp and pytest versions.
- The phone app's tests must really run: in "current", run `node --test tests/js/` as its own step and fail the job if pytest skips anything. In the Debian jobs only the Node-dependent tests may skip.
- If a job fails, read its annotations first ("not acquired by Runner" means rerun). If the program really fails on a Debian release's packages, that is a finding: change, skip or loosen no test, leave the pull request a draft with that job red, and report the failing tests and the likely cause.
- The tests have only ever run with aiohttp 3.14 from PyPI, so the two Debian jobs are the first check of what the Pi will use.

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

- **Start fresh at each phase, and at each bench sitting.** A sitting ends by committing the filled rows of the "Numbers to bring back" table, so the next session starts from the repository.
- **"Done" must be checkable:** the tests pass, the bench table has its numbers, and a review ran at plan time and before done.

## History

Split on 22 December 2026 from the `crab-robot/` folder of the owner's third-hand repository (branch `claude/robot-xbox-mobile-control-d57922` there). That old copy is no longer the working copy; the owner chose to delete it once the session that made it is archived.
