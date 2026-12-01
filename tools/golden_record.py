"""Golden test, step 1 (Sprint 3, checklist row 6): record policy inputs and outputs in Isaac Lab.

Plays one checkpoint in the task's training config (1 env, flat plane, fixed command, no pushes, no command
resampling, observation noise OFF so the deploy side can rebuild the exact same input from the raw robot state)
and saves N consecutive policy steps to an .npz:

  obs      (N, 45)  policy input vector, as given to the actor
  action   (N, 12)  actor output (raw action, before scale/offset; clip_actions is None for this task)
  gyro     (N, 3)   root_ang_vel_b, rad/s (what the IMU gyroscope measures)
  quat     (N, 4)   root_quat_w, (w, x, y, z)
  q, dq    (N, 12)  joint position / velocity, Isaac Lab joint order
  cmd      (N, 3)   velocity command (vx, vy, wz)
  joint_names, default_joint_pos, step_dt, checkpoint

The deploy-side comparison is tools/golden_compare.py (python onnxruntime) and deploy/go2/tools/golden.cpp
(the controller's own C++ observation manager + ONNX runner).

Usage (from the unitree_rl_lab root):
  cd external/unitree_rl_lab
  PYTHONUNBUFFERED=1 python ../../tools/golden_record.py --headless --task Unitree-Go2-Velocity-FullCmd \
      --checkpoint ../../experiments/own_flat_seed44_20261127-1505/url_log/model_2999.pt \
      --out ../../experiments/golden/golden.npz
"""

import argparse
import os
import sys

from isaaclab.app import AppLauncher

parser = argparse.ArgumentParser(description="Record golden (input, action) pairs from Isaac Lab playback.")
parser.add_argument("--task", required=True)
parser.add_argument("--checkpoint", required=True)
parser.add_argument("--out", required=True)
parser.add_argument("--steps", type=int, default=200)
parser.add_argument("--vx", type=float, default=0.5)
parser.add_argument("--seed", type=int, default=0)
AppLauncher.add_app_launcher_args(parser)
args_cli = parser.parse_args()
simulation_app = AppLauncher(args_cli).app

import gymnasium as gym  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from importlib.metadata import version  # noqa: E402

from rsl_rl.runners import OnPolicyRunner  # noqa: E402

import isaaclab_tasks  # noqa: E402,F401
from isaaclab_rl.rsl_rl import RslRlVecEnvWrapper, handle_deprecated_rsl_rl_cfg  # noqa: E402
from isaaclab_tasks.utils import load_cfg_from_registry, parse_env_cfg  # noqa: E402

import unitree_rl_lab.tasks  # noqa: E402,F401

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "unitree_rl_lab"))
import epic_tasks  # noqa: E402,F401


def main():
    cfg = parse_env_cfg(args_cli.task, device=args_cli.device, num_envs=1)
    cfg.seed = args_cli.seed
    cfg.episode_length_s = 1.0e4
    cfg.scene.terrain.terrain_type = "plane"
    cfg.scene.terrain.terrain_generator = None
    for name in ("terrain_levels", "lin_vel_cmd_levels"):
        if hasattr(cfg.curriculum, name):
            setattr(cfg.curriculum, name, None)
    c = cfg.commands.base_velocity
    c.resampling_time_range = (1.0e6, 1.0e6)
    c.rel_standing_envs = 0.0
    c.heading_command = False
    c.rel_heading_envs = 0.0
    c.debug_vis = False
    c.ranges.lin_vel_x = (args_cli.vx, args_cli.vx)
    c.ranges.lin_vel_y = (0.0, 0.0)
    c.ranges.ang_vel_z = (0.0, 0.0)
    if hasattr(cfg.events, "push_robot"):
        cfg.events.push_robot = None
    cfg.observations.policy.enable_corruption = False  # no noise: deploy side rebuilds inputs from raw state
    cfg.terminations.time_out = None

    agent_cfg = load_cfg_from_registry(args_cli.task, "rsl_rl_cfg_entry_point")
    agent_cfg = handle_deprecated_rsl_rl_cfg(agent_cfg, version("rsl-rl-lib"))
    agent_cfg.device = args_cli.device or agent_cfg.device

    env = RslRlVecEnvWrapper(gym.make(args_cli.task, cfg=cfg), clip_actions=agent_cfg.clip_actions)
    uenv = env.unwrapped
    runner = OnPolicyRunner(env, agent_cfg.to_dict(), log_dir=None, device=agent_cfg.device)
    runner.load(args_cli.checkpoint)
    policy = runner.get_inference_policy(device=uenv.device)
    robot = uenv.scene["robot"]

    rec = {k: [] for k in ("obs", "action", "gyro", "quat", "q", "dq", "cmd")}
    with torch.inference_mode():
        obs, _ = env.reset()
        for _ in range(args_cli.steps):
            act = policy(obs)
            rec["obs"].append(obs["policy"][0].cpu().numpy())
            rec["action"].append(act[0].cpu().numpy())
            rec["gyro"].append(robot.data.root_ang_vel_b[0].cpu().numpy())
            rec["quat"].append(robot.data.root_quat_w[0].cpu().numpy())
            rec["q"].append(robot.data.joint_pos[0].cpu().numpy())
            rec["dq"].append(robot.data.joint_vel[0].cpu().numpy())
            rec["cmd"].append(uenv.command_manager.get_command("base_velocity")[0].cpu().numpy())
            obs, _, dones, _ = env.step(act)
            if bool(dones[0]):
                sys.exit("robot fell / reset during golden recording; pick another seed")

    out = {k: np.stack(v).astype(np.float32) for k, v in rec.items()}
    out["joint_names"] = np.array(robot.joint_names)
    out["default_joint_pos"] = robot.data.default_joint_pos[0].cpu().numpy().astype(np.float32)
    out["step_dt"] = np.float32(uenv.step_dt)
    out["checkpoint"] = np.array(os.path.realpath(args_cli.checkpoint))
    os.makedirs(os.path.dirname(os.path.abspath(args_cli.out)), exist_ok=True)
    np.savez(args_cli.out, **out)
    print(f"[golden] {args_cli.steps} steps, obs {out['obs'].shape}, action {out['action'].shape}, "
          f"mean vx cmd {out['cmd'][:, 0].mean():.3f}; joints {list(robot.joint_names)}", flush=True)
    print(f"[golden] wrote {args_cli.out}", flush=True)
    env.close()


if __name__ == "__main__":
    main()
    simulation_app.close()
