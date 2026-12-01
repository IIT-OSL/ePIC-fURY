# Sim-to-sim results (checklist row 7)

Real deploy controller (`deploy/go2/build/go2_ctrl`, policy seed 44 model_2999) against unitree_mujoco 3.3.6 (flat scene), DDS on loopback; commands from a virtual gamepad through the remote path. Metrics after a 2 s settle per command, body frame, base origin. Isaac Lab columns: fixed-protocol eval of the same policy (64 envs, 20 s, results/eval_summary.md).

| Command | (vx, vy, wz) | measured vx / vy / wz | lin. RMSE MuJoCo | lin. RMSE Isaac | yaw RMSE MuJoCo | yaw RMSE Isaac | max tilt (deg) | height (m) | fell | action rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stand | (0.0, 0.0, 0.0) | 0.00 / -0.00 / 0.00 | 0.000 | 0.021 | 0.001 | 0.044 | 0.5 | 0.363 | no | 0.000 |
| walk_0.5 | (0.5, 0.0, 0.0) | 0.41 / 0.00 / 0.01 | 0.092 | 0.044 | 0.024 | 0.050 | 2.5 | 0.374 | no | 0.123 |
| walk_1.0 | (1.0, 0.0, 0.0) | 0.90 / -0.00 / 0.00 | 0.108 | 0.061 | 0.036 | 0.052 | 3.1 | 0.388 | no | 0.171 |
| backward_-0.5 | (-0.5, 0.0, 0.0) | -0.39 / 0.01 / -0.01 | 0.112 | 0.064 | 0.023 | 0.053 | 2.6 | 0.374 | no | 0.128 |
| sidestep_0.3 | (0.0, 0.3, 0.0) | -0.01 / 0.23 / 0.02 | 0.080 | 0.048 | 0.028 | 0.053 | 2.6 | 0.373 | no | 0.130 |
| turn_0.8 | (0.0, 0.0, 0.8) | -0.01 / -0.02 / 0.51 | 0.033 | 0.027 | 0.289 | 0.074 | 1.9 | 0.370 | no | 0.111 |

Action rate = mean |a_t - a_(t-1)| over joints and steps (raw policy output). Isaac Lab reference (golden recording, walk 0.5, no noise): 0.145.

## Controller loop timing (policy thread, from the controller's CSV log)

| steps | rate (Hz) | period mean (ms) | std (ms) | p1 / p50 / p99 (ms) | max (ms) | > 25 ms | > 40 ms | < 15 ms | compute mean / max (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4431 | 50.00 | 20.000 | 0.055 | 19.99 / 20.00 / 20.01 | 21.5 | 0 | 0 | 0 | 0.028 / 0.195 |

