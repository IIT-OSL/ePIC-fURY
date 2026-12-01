# Sim-to-sim results (checklist row 7)

Real deploy controller (`deploy/go2/build/go2_ctrl`, policy seed 44 model_2999) against unitree_mujoco 3.3.6 (flat scene), DDS on loopback; commands from a virtual gamepad through the remote path. Metrics after a 2 s settle per command, body frame, base origin. Isaac Lab columns: fixed-protocol eval of the same policy (64 envs, 20 s, results/eval_summary.md).

| Command | (vx, vy, wz) | measured vx / vy / wz | lin. RMSE MuJoCo | lin. RMSE Isaac | yaw RMSE MuJoCo | yaw RMSE Isaac | max tilt (deg) | height (m) | fell | action rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stand | (0.0, 0.0, 0.0) | -0.00 / 0.00 / 0.00 | 0.000 | 0.021 | 0.000 | 0.044 | 2.0 | 0.366 | no | 0.000 |
| walk_0.5 | (0.5, 0.0, 0.0) | 0.37 / 0.00 / 0.00 | 0.129 | 0.044 | 0.023 | 0.050 | 2.0 | 0.373 | no | 0.112 |
| walk_1.0 | (1.0, 0.0, 0.0) | 0.84 / -0.00 / 0.01 | 0.164 | 0.061 | 0.043 | 0.052 | 2.6 | 0.387 | no | 0.158 |
| backward_-0.5 | (-0.5, 0.0, 0.0) | -0.35 / 0.00 / -0.01 | 0.157 | 0.064 | 0.020 | 0.053 | 2.5 | 0.373 | no | 0.117 |
| sidestep_0.3 | (0.0, 0.3, 0.0) | -0.01 / 0.17 / 0.02 | 0.133 | 0.048 | 0.027 | 0.053 | 2.5 | 0.373 | no | 0.109 |
| turn_0.8 | (0.0, 0.0, 0.8) | -0.01 / -0.02 / 0.45 | 0.035 | 0.027 | 0.356 | 0.074 | 1.8 | 0.371 | no | 0.102 |

Action rate = mean |a_t - a_(t-1)| over joints and steps (raw policy output). Isaac Lab reference (golden recording, walk 0.5, no noise): 0.145.

## Controller loop timing (policy thread, from the controller's CSV log)

| steps | rate (Hz) | period mean (ms) | std (ms) | p1 / p50 / p99 (ms) | max (ms) | > 25 ms | > 40 ms | < 15 ms | compute mean / max (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4431 | 50.00 | 20.000 | 0.060 | 19.98 / 20.00 / 20.02 | 21.9 | 0 | 0 | 0 | 0.024 / 0.199 |

