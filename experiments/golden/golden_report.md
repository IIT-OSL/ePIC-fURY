# Golden test (checklist row 6)

- Golden file: `experiments/golden/golden.npz` (200 consecutive policy steps, 1 env, command vx = 0.50 m/s, observation noise off)
- Checkpoint: `/home/root-daham/ePICfURY/ePIC-fURY/external/unitree_rl_lab/logs/rsl_rl/unitree_go2_velocity_fullcmd/2026-11-27_15-05-51_own_seed44_20261127-1505/model_2999.pt`
- Deploy policy dir: `deploy/go2/policy` (the files the controller loads)
- Pass threshold: max |diff| <= 0.0001

| Comparison | max abs diff | mean abs diff | Result |
| --- | --- | --- | --- |
| A. ONNX (python onnxruntime) action vs Isaac Lab action | 1.07e-06 | 1.06e-07 | PASS |
| B. go2_golden: rebuilt input vector vs Isaac Lab input | 2.68e-06 | 9.67e-08 | PASS |
|   B. base_ang_vel (cols 0-2) | 4.29e-10 | | PASS |
|   B. projected_gravity (cols 3-5) | 4.99e-10 | | PASS |
|   B. velocity_commands (cols 6-8) | 4.77e-07 | | PASS |
|   B. joint_pos_rel (cols 9-20) | 4.99e-10 | | PASS |
|   B. joint_vel_rel (cols 21-32) | 5.00e-10 | | PASS |
|   B. last_action (cols 33-44) | 2.68e-06 | | PASS |
| C. go2_golden: action vs Isaac Lab action | 2.68e-06 | 3.25e-07 | PASS |
| C. go2_golden: joint target vs Isaac Lab action*0.25 + default | 5.91e-07 | 8.14e-08 | PASS |
|   (go2_golden: 200 steps, obs dim 45, wrote /tmp/tmp6yae8fhe/out.csv) | | | |

**Overall: PASS**

