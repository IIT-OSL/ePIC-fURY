# Deploy notes (Sprint 3): controller, build, sim-to-sim, robot bundle

Written 2026-11-30. Policy deployed: seed 44, `model_2999` (`experiments/own_flat_seed44_20261127-1505`), copied to
`deploy/go2/policy/` (`params/deploy.yaml`, `exported/policy.onnx`, `SHA256SUMS`).
**The controller runs on the Go2's onboard computer** (Daham, 30 Nov): Jetson, aarch64, Ubuntu 20.04 assumed (JetPack 5).

## Pieces and paths

| Piece | Path | What |
| --- | --- | --- |
| Controller sources | `external/unitree_rl_lab/deploy` (commit 4960b84, unchanged) | Unitree's C++ `go2_ctrl`: FSM + Isaac-Lab-like observation/action managers + onnxruntime |
| Our build | `deploy/go2/CMakeLists.txt` | builds the upstream sources out of tree; links the versioned `libonnxruntime.so.1.22.0`; our include dir first |
| Our controller change | `deploy/go2/include/FSM/State_RLBase.h`, `deploy/go2/include/epic_csv_logger.h` | copy of the upstream header + per-step CSV logging (writer thread, no disk I/O in the policy loop) |
| Controller config | `deploy/go2/config/config.yaml` | upstream copy, only `policy_dir: policy` changed |
| x86 build (sim) | `deploy/go2/build/` (`go2_ctrl`, `go2_golden`, `go2_sim_monitor`) | `bash scripts/setup_deploy.sh` (also builds unitree_sdk2 -> /usr/local and unitree_mujoco) |
| **Robot bundle (aarch64)** | `dist/go2_robot_bundle_aarch64.tar.gz` | `bash scripts/build_robot_bundle.sh`: arm64 Ubuntu 20.04 container build, self-contained, tested in a clean container |
| Robot steps | `deploy/go2/README_ROBOT.md` (also inside the bundle) | copy, self-test, start, remote, logs |
| Printed sheets | `slides/wso2_sheets.pdf` (`tools/make_wso2_sheets.py`) | checklist, protocol, trial sheet, bring list + command card |
| unitree_sdk2 | `external/unitree_sdk2` (b7fec60), installed to `/usr/local` | DDS (CycloneDDS), LowCmd/LowState, MotionSwitcher |
| unitree_mujoco | `external/unitree_mujoco` (1eb6642) + MuJoCo 3.3.6 | simulator speaking the robot's DDS topics |

## Build commands
```
bash scripts/setup_deploy.sh            # x86: apt deps, clones at pinned commits, sdk2, go2_ctrl, MuJoCo; ends with ALL OK
bash scripts/build_robot_bundle.sh      # aarch64 robot bundle in docker (needs arm64 binfmt; the script installs it)
```

## Controller state machine (deploy/go2/config/config.yaml, upstream values)

| State | id | Motor command | Leaves to |
| --- | --- | --- | --- |
| Passive (start state) | 1 | kp 0, kd 3 on all motors, q target = measured q (damping only) | FixStand: **LT + A** (L2 + A) |
| FixStand | 2 | interpolates to the lying pose (t 0-1 s) then the stand pose `[0, 0.8, -1.5] x 4` (t 1-2 s); Kp 60/80/80, Kd 5/4/4 (hip/thigh/calf) | Velocity: **start**; Passive: **LT + B** |
| Velocity (RLBase, the policy) | 3 | Kp 25, Kd 0.5 (deploy.yaml); q target = action x 0.25 + default pose, 50 Hz policy thread; LowCmd republished at 1 kHz | Passive: **LT + B** |
| any state | | | Passive automatically if LowState times out; from Velocity also if tilt > 1.0 rad |

Start-up: `go2_ctrl` listens on `rt/lowcmd` for 0.2 s; if another program (Unitree's motion service) publishes, it prints
`The other process is using the lowcmd channel` and switches that service off via `MotionSwitcherClient::ReleaseMode()`
(`unitree::robot::go2::shutdown()`), then waits for LowState. The robot goes limp at that moment: start only lying
down or hung.

## Joystick bindings (Unitree wireless remote; LT = L2)

| Input | Effect |
| --- | --- |
| LT + A | Passive -> FixStand |
| start | FixStand -> Velocity |
| LT + B | FixStand / Velocity -> Passive (abort) |
| left stick up/down (ly) | `vx = ly`, clamped to [-1.0, 1.0] m/s |
| left stick left/right (lx) | `vy = -lx`, clamped to [-0.4, 0.4] m/s (saturates at 40 % stick) |
| right stick left/right (rx) | `wz = -rx`, clamped to [-1.0, 1.0] rad/s (stick left = counter-clockwise) |

Each stick axis goes through a low-pass (`smooth = 0.03` per 1 kHz update, ~33 ms) and a 0.01 deadzone
(`unitree_joystick.hpp`). Commands are analog; the CSV log records the value actually fed to the policy.

## CSV log (our addition)
`<bundle or deploy/go2>/logs/go2_ctrl_YYYYMMDD-HHMMSS.csv`, one per process, rows every policy step in the Velocity
state: wall time, segment, step, command, all 45 policy inputs, 12 raw actions, 12 joint targets, measured q / dq /
tau_est (Isaac Lab joint order), IMU rpy, loop period, compute time, logging time. Column list: top of
`deploy/go2/include/epic_csv_logger.h`. Off with `EPIC_NO_CSV=1`. First lines of a real log: see "Logging test" below.

## Verification (no robot), 30 Nov
| Row | Result | File |
| --- | --- | --- |
| 1-5 config | all PASS | `experiments/deploy_check.md` (`tools/check_deploy_cfg.py`) |
| 6 golden | PASS, max diff 2.7e-6 (x86); aarch64 build: see `dist/selftest_clean_container.log` | `experiments/golden/golden_report.md` |
| 7 sim-to-sim | stands, walks, turns, no fall; 50.00 Hz, period std 0.06 ms; tracks ~25 % slow (turning ~45 % slow) | `results/sim2sim/sim2sim_metrics.md`, `results/sim2sim/clips/` |

Sim-to-sim set-up: `tools/sim2sim.py` (flat scene, virtual Xbox pad through uinput -> unitree_mujoco -> LowState
wireless_remote -> controller, i.e. the same path as the real remote), `tools/sim2sim_analyze.py` (metrics, plot,
chase-camera clips re-rendered from the logged MuJoCo state). The speed gap is not a command or timing problem
(commands arrive exactly; MuJoCo real-time factor 1.00). Removing unitree_mujoco's joint friction/damping/armature
(diagnostic run `results/sim2sim_diag_no_joint_friction/`) closes only part of it (walk 1.0: 0.84 -> 0.90 m/s; turn
0.45 -> 0.51 rad/s); the rest is the MuJoCo vs PhysX contact/actuator difference. Training is untouched.

## Known limitations / for Daham
- Velocity is commanded by stick deflection only (no exact set-points). 0.3 m/s = 30 % stick.
- `State_RLBase::enter` writes Kp/Kd by SDK motor index without `joint_ids_map`; harmless because all 12 gains are equal
  (25 / 0.5). A policy with per-joint gains would need that fixed.
- After a late policy step the upstream loop runs the missed steps back to back (`sleep_until` keeps the old schedule).
  Seen once in the first sim-to-sim run (154 ms and 97 ms stalls, then 4-7 instant steps), not in the run with the
  asynchronous logger. Check `period_ms` in the robot logs.
- The aarch64 bundle is tested under emulation in an Ubuntu 20.04 container, not on a Jetson. The on-robot self-test
  (`selftest/selftest.sh`) is the first real aarch64 run; it does not touch the network or motors.
