# Go2 onboard deploy bundle (aarch64): steps on the robot

Policy: seed 44, `model_2999` (`experiments/own_flat_seed44_20261127-1505`), flat-ground blind velocity policy, 50 Hz,
Kp 25 / Kd 0.5, action scale 0.25. Controller: unitree_rl_lab `go2_ctrl` (commit 4960b84) + ePIC fURY per-step CSV log.
Built for the Go2 Edu's Jetson (aarch64, Ubuntu 20.04); `BUILD_INFO.txt` says exactly how. All commands below are
typed by Daham, by hand, on site.

## 0. Before leaving
- Copy `dist/go2_robot_bundle_aarch64.tar.gz` (+ `.sha256`) to the laptop and a USB stick.
- Printed sheets: `slides/wso2_sheets.pdf`.

## 1. Copy to the robot computer
Laptop Ethernet to the Go2 (laptop address 192.168.123.x, e.g. .51). Unitree default for the Edu computer:
`ssh unitree@192.168.123.18` (password `123`); ask WSO2 if they changed it.
```
scp go2_robot_bundle_aarch64.tar.gz* unitree@192.168.123.18:~
ssh unitree@192.168.123.18
sha256sum -c go2_robot_bundle_aarch64.tar.gz.sha256
tar -xzf go2_robot_bundle_aarch64.tar.gz && cd go2_robot_bundle_aarch64
```

## 2. Self-test (safe: no network, no motors)
```
./selftest/selftest.sh          # must end with: SELFTEST PASS
```
It checks: aarch64, every library resolves, policy checksums, and the golden test (controller code vs Isaac Lab,
200 steps, max diff <= 1e-4). If it fails: stop, copy the output back.

## 3. Find the robot-network interface
```
ip -4 -br addr                  # the one with 192.168.123.x, usually eth0
```

## 4. Start the controller
Robot **lying down or hanging in the harness**. At start `go2_ctrl` sees Unitree's motion service on `rt/lowcmd`, prints
`The other process is using the lowcmd channel` and switches that service off (MotionSwitcher ReleaseMode). That is
expected; the robot goes limp at that moment, which is why it must not be standing.
```
./run_robot.sh eth0             # checks the interface has 192.168.123.x, shows the remote card, waits for Enter
```
Wait for `FSM: Start Passive`.

## 5. Remote (Unitree wireless remote; L2 = LT)
| Buttons | Transition |
| --- | --- |
| L2 + A | Passive -> FixStand (stands up over 2 s; FixStand gains Kp 60/80, Kd 5/4) |
| start | FixStand -> policy |
| **L2 + B** | **policy or FixStand -> Passive (damping only). ABORT.** |
| left stick up/down | vx, full stick = 1.0 m/s (0.3 m/s = 30 % stick) |
| left stick left/right | vy, clamped at 0.4 m/s |
| right stick left/right | yaw rate, full stick = 1.0 rad/s |

Automatic Passive: tilt above 1.0 rad (57 deg), or no robot state for a moment.
Commands are analog: the CSV log records the exact command sent every step.

## 6. After each session
- L2 + B (Passive), robot lying down, then Ctrl+C in the terminal.
- Copy the logs back: `scp unitree@192.168.123.18:~/go2_robot_bundle_aarch64/logs/*.csv .` -> repo `robot_logs/<YYYYMMDD>/`.
- Unitree's motion service comes back after a robot reboot.

## What was verified before the visit (workstation, no robot)
- Checklist rows 1-5 (joint order, scaling, 50 Hz, gains, inputs): `experiments/deploy_check.md`, all PASS.
- Golden test (row 6): `experiments/golden/golden_report.md`, max diff 2.7e-6; repeated in this aarch64 build.
- Sim-to-sim (row 7): `results/sim2sim/sim2sim_metrics.md`. The x86 build of the same sources drove MuJoCo through all
  states and 6 commands without a fall; MuJoCo tracks ~25 % slower than commanded (~45 % for turning), so expect the
  real robot to also be slower than the stick says.
