"""Sim-to-sim analysis (Sprint 3, checklist row 7) for a folder written by tools/sim2sim.py.

Inputs in <dir>: events.csv (phases), monitor.csv (unitree_mujoco ground truth, 100 Hz), controller_go2_ctrl_*.csv
(the controller's own per-step log). Outputs in <dir>:
  sim2sim_metrics.csv / .md   per command: velocity tracking vs command (body frame, after a 2 s settle), yaw-rate
                              tracking, tilt, base height, falls, action rate; Isaac Lab eval of the same policy beside it
  loop_timing.csv             controller policy-loop period statistics (from period_ms in the controller log)
  sim2sim_velocity.png/.csv   grayscale plot: command vs measured vx, vy, wz over the session (1600x900)
  clips/NN_<phase>.mp4        chase-camera re-render of each phase from the logged robot state (MuJoCo, same scene)

Usage (env_isaaclab; MUJOCO_GL=egl is set automatically):
  python tools/sim2sim_analyze.py --dir results/sim2sim --isaac_eval experiments/own_flat_seed44_20261127-1505/eval.csv
"""

import argparse
import csv
import glob
import math
import os
import subprocess

os.environ.setdefault("MUJOCO_GL", "egl")

import numpy as np  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SDK_ORDER = ["FR_hip_joint", "FR_thigh_joint", "FR_calf_joint", "FL_hip_joint", "FL_thigh_joint", "FL_calf_joint",
             "RR_hip_joint", "RR_thigh_joint", "RR_calf_joint", "RL_hip_joint", "RL_thigh_joint", "RL_calf_joint"]
SETTLE = 2.0

ap = argparse.ArgumentParser()
ap.add_argument("--dir", required=True)
ap.add_argument("--isaac_eval", default=None)
ap.add_argument("--scene", default=os.path.join(ROOT, "deploy/sim2sim/mjcf/scene_flat.xml"))
ap.add_argument("--no_render", action="store_true")
args = ap.parse_args()
D = os.path.abspath(args.dir)


def read_csv(p):
    return np.genfromtxt(p, delimiter=",", names=True, dtype=None, encoding=None)


ev = read_csv(os.path.join(D, "events.csv"))
mon = read_csv(os.path.join(D, "monitor.csv"))
ctl = read_csv(sorted(glob.glob(os.path.join(D, "controller_go2_ctrl_*.csv")))[-1])

# phases: (name, t0, t1, cmd)
phases = []
for i in range(len(ev) - 1):
    if ev["event"][i] == "phase":
        phases.append((str(ev["phase"][i]), float(ev["wall_time"][i]), float(ev["wall_time"][i + 1]),
                       (float(ev["cmd_vx"][i]), float(ev["cmd_vy"][i]), float(ev["cmd_wz"][i]))))


def quat_rotate_inv(q, v):  # q (N,4) wxyz, v (N,3): world -> body
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    qv = np.stack([x, y, z], 1)
    t = 2.0 * np.cross(qv, v)
    return v - w[:, None] * t + np.cross(qv, t)


tm = mon["wall_time"]
quat = np.stack([mon["qw"], mon["qx"], mon["qy"], mon["qz"]], 1)
vw = np.stack([mon["vx_w"], mon["vy_w"], mon["vz_w"]], 1)
vb = quat_rotate_inv(quat, vw)
gz = mon["gz"]
grav_b = quat_rotate_inv(quat, np.tile([0, 0, -1.0], (len(quat), 1)))
tilt = np.arccos(np.clip(-grav_b[:, 2], -1, 1))
# frame_vel is the IMU site velocity; the site sits 2.6 cm behind / 4.2 cm above the base origin. While turning
# that adds wz x r (~0.02 m/s at 0.8 rad/s) to vy_b; the Isaac Lab eval uses the base origin. Correct for it:
r_site = np.array([-0.02557, 0.0, 0.04232])
wb = np.stack([mon["gx"], mon["gy"], mon["gz"]], 1)
vb = vb - np.cross(wb, np.tile(r_site, (len(wb), 1)))

ta = ctl["wall_time"]
acts = np.stack([ctl[f"act_{i}"] for i in range(12)], 1)
isaac = {}
if args.isaac_eval:
    for r in csv.DictReader(open(args.isaac_eval)):
        isaac[r["condition"]] = r

rows = []
for name, t0, t1, cmd in phases:
    if name in ("passive", "fixstand", "settle", "passive_exit"):
        continue
    sel = (tm >= t0 + SETTLE) & (tm < t1)
    selc = (ta >= t0 + SETTLE) & (ta < t1)
    e_lin = (vb[sel, 0] - cmd[0]) ** 2 + (vb[sel, 1] - cmd[1]) ** 2
    e_yaw = (gz[sel] - cmd[2]) ** 2
    a = acts[selc]
    fell = bool((mon["pz"][(tm >= t0) & (tm < t1)] < 0.2).any() or (tilt[(tm >= t0) & (tm < t1)] > 1.0).any())
    row = {
        "condition": name, "cmd_vx": cmd[0], "cmd_vy": cmd[1], "cmd_wz": cmd[2],
        "vx_mean": vb[sel, 0].mean(), "vy_mean": vb[sel, 1].mean(), "wz_mean": gz[sel].mean(),
        "lin_vel_rmse": math.sqrt(e_lin.mean()), "yaw_rmse": math.sqrt(e_yaw.mean()),
        "tilt_max_deg": math.degrees(tilt[sel].max()), "height_mean": mon["pz"][sel].mean(),
        "fell": int(fell), "action_rate": float(np.abs(np.diff(a, axis=0)).mean()) if len(a) > 1 else float("nan"),
        "samples": int(sel.sum()),
    }
    if name in isaac:
        row["isaac_lin_vel_rmse"] = float(isaac[name]["lin_vel_rmse"])
        row["isaac_yaw_rmse"] = float(isaac[name]["yaw_rmse"])
        row["isaac_fall_rate"] = float(isaac[name]["fall_rate"])
    rows.append(row)

keys = list(rows[0].keys()) + [k for k in ("isaac_lin_vel_rmse", "isaac_yaw_rmse", "isaac_fall_rate") if k not in rows[0]]
with open(os.path.join(D, "sim2sim_metrics.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=keys)
    w.writeheader()
    w.writerows(rows)

# golden (Isaac Lab, 1 env, walk 0.5, no noise) action rate as a reference for "shaking"
gold = os.path.join(ROOT, "experiments/golden/golden.npz")
gold_rate = float(np.abs(np.diff(np.load(gold)["action"], axis=0)).mean()) if os.path.exists(gold) else float("nan")

# loop timing over the policy segment
per = ctl["period_ms"][1:]
comp = ctl["compute_ms"]
timing = {
    "steps": len(ctl), "period_mean_ms": per.mean(), "period_std_ms": per.std(),
    "period_p01_ms": np.percentile(per, 1), "period_p50_ms": np.median(per), "period_p99_ms": np.percentile(per, 99),
    "period_max_ms": per.max(), "n_over_25ms": int((per > 25).sum()), "n_over_40ms": int((per > 40).sum()),
    "n_under_15ms": int((per < 15).sum()), "compute_mean_ms": comp.mean(), "compute_max_ms": comp.max(),
    "rate_hz": (len(ctl) - 1) / (ctl["wall_time"][-1] - ctl["wall_time"][0]),
}
with open(os.path.join(D, "loop_timing.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(timing.keys())
    w.writerow([f"{v:.4f}" if isinstance(v, float) else v for v in timing.values()])

md = ["# Sim-to-sim results (checklist row 7)", "",
      "Real deploy controller (`deploy/go2/build/go2_ctrl`, policy seed 44 model_2999) against unitree_mujoco 3.3.6 "
      "(flat scene), DDS on loopback; commands from a virtual gamepad through the remote path. Metrics after a "
      f"{SETTLE:.0f} s settle per command, body frame, base origin. Isaac Lab columns: fixed-protocol eval of the same "
      "policy (64 envs, 20 s, results/eval_summary.md).", "",
      "| Command | (vx, vy, wz) | measured vx / vy / wz | lin. RMSE MuJoCo | lin. RMSE Isaac | yaw RMSE MuJoCo | yaw RMSE Isaac | "
      "max tilt (deg) | height (m) | fell | action rate |",
      "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
for r in rows:
    md.append(f"| {r['condition']} | ({r['cmd_vx']}, {r['cmd_vy']}, {r['cmd_wz']}) | "
              f"{r['vx_mean']:.2f} / {r['vy_mean']:.2f} / {r['wz_mean']:.2f} | {r['lin_vel_rmse']:.3f} | "
              f"{r.get('isaac_lin_vel_rmse', float('nan')):.3f} | {r['yaw_rmse']:.3f} | {r.get('isaac_yaw_rmse', float('nan')):.3f} | "
              f"{r['tilt_max_deg']:.1f} | {r['height_mean']:.3f} | {'YES' if r['fell'] else 'no'} | {r['action_rate']:.3f} |")
md += ["", f"Action rate = mean |a_t - a_(t-1)| over joints and steps (raw policy output). Isaac Lab reference "
       f"(golden recording, walk 0.5, no noise): {gold_rate:.3f}.", "",
       "## Controller loop timing (policy thread, from the controller's CSV log)", "",
       "| steps | rate (Hz) | period mean (ms) | std (ms) | p1 / p50 / p99 (ms) | max (ms) | > 25 ms | > 40 ms | < 15 ms | "
       "compute mean / max (ms) |",
       "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
       f"| {timing['steps']} | {timing['rate_hz']:.2f} | {timing['period_mean_ms']:.3f} | {timing['period_std_ms']:.3f} | "
       f"{timing['period_p01_ms']:.2f} / {timing['period_p50_ms']:.2f} / {timing['period_p99_ms']:.2f} | "
       f"{timing['period_max_ms']:.1f} | {timing['n_over_25ms']} | {timing['n_over_40ms']} | {timing['n_under_15ms']} | "
       f"{timing['compute_mean_ms']:.3f} / {timing['compute_max_ms']:.3f} |", ""]
open(os.path.join(D, "sim2sim_metrics.md"), "w").write("\n".join(md) + "\n")
print("\n".join(md))

# ---------------------------------------------------------------- plot (grayscale, 1600x900)
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

t_start = phases[0][1]
cmd_t = np.zeros((len(tm), 3))
for name, t0, t1, cmd in phases:
    cmd_t[(tm >= t0) & (tm < t1)] = cmd
fig, axs = plt.subplots(3, 1, figsize=(16, 9), dpi=100, sharex=True)
labels = [("vx (m/s)", vb[:, 0], 0), ("vy (m/s)", vb[:, 1], 1), ("yaw rate (rad/s)", gz, 2)]
for ax, (lab, y, k) in zip(axs, labels):
    ax.plot(tm - t_start, y, color="0.55", lw=1.0, label="measured (MuJoCo)")
    ax.plot(tm - t_start, cmd_t[:, k], color="black", lw=2.0, ls="--", label="command")
    ax.set_ylabel(lab, fontsize=14)
    ax.grid(color="0.85")
    ax.tick_params(labelsize=12)
for name, t0, t1, cmd in phases:
    if name not in ("settle",):
        axs[0].text(t0 - t_start + 0.3, axs[0].get_ylim()[1] * 0.85, name, fontsize=11, color="0.2")
        for ax in axs:
            ax.axvline(t0 - t_start, color="0.75", lw=0.8)
axs[0].legend(loc="lower right", fontsize=12)
axs[-1].set_xlabel("time (s)", fontsize=14)
fig.suptitle("Sim-to-sim: deploy controller + seed 44 policy in MuJoCo", fontsize=16)
fig.tight_layout()
fig.savefig(os.path.join(D, "sim2sim_velocity.png"), facecolor="white")
np.savetxt(os.path.join(D, "sim2sim_velocity.csv"),
           np.column_stack([tm - t_start, cmd_t, vb[:, 0], vb[:, 1], gz]), delimiter=",",
           header="t,cmd_vx,cmd_vy,cmd_wz,vx_b,vy_b,wz", comments="", fmt="%.5f")

# ---------------------------------------------------------------- chase-camera clips
if not args.no_render:
    import mujoco  # noqa: E402

    model = mujoco.MjModel.from_xml_path(args.scene)
    data = mujoco.MjData(model)
    W, H, FPS = 1280, 720, 30
    model.vis.global_.offwidth, model.vis.global_.offheight = W, H
    renderer = mujoco.Renderer(model, H, W)
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.distance, cam.elevation = 2.2, -18.0
    site_off = model.site("imu").pos.copy()
    qadr = [model.joint(n).qposadr[0] for n in SDK_ORDER]
    import cv2  # noqa: E402

    os.makedirs(os.path.join(D, "clips"), exist_ok=True)
    clip_phases = [p for p in phases if p[0] != "settle"]
    for k, (name, t0, t1, cmd) in enumerate(clip_phases):
        if name == "passive":  # passive + fixstand in one clip shows the stand-up
            t1 = clip_phases[k + 1][2]
        if name == "fixstand":
            continue
        path = os.path.join(D, "clips", f"{k:02d}_{name}.mp4")
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                               "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                               "-crf", "20", path], stdin=subprocess.PIPE)
        for t in np.arange(t0, t1, 1.0 / FPS):
            i = min(np.searchsorted(tm, t), len(tm) - 1)
            q = quat[i]
            data.qpos[3:7] = q
            R = np.zeros(9)
            mujoco.mju_quat2Mat(R, q)
            data.qpos[0:3] = np.array([mon["px"][i], mon["py"][i], mon["pz"][i]]) - R.reshape(3, 3) @ site_off
            for j in range(12):
                data.qpos[qadr[j]] = mon[f"q_sdk_{j}"][i]
            mujoco.mj_forward(model, data)
            cam.lookat[:] = data.qpos[0:3]
            cam.azimuth = 135.0
            renderer.update_scene(data, cam)
            img = np.ascontiguousarray(renderer.render())
            w0 = (tm >= t - 1.0) & (tm <= t)
            txt1 = f"{name}   command vx {cmd[0]:+.2f}  vy {cmd[1]:+.2f}  wz {cmd[2]:+.2f}"
            txt2 = (f"measured (1 s avg) vx {vb[w0, 0].mean():+.2f}  vy {vb[w0, 1].mean():+.2f}  wz {gz[w0].mean():+.2f}"
                    f"   t = {t - t0:4.1f} s")
            for y, s in ((40, txt1), (80, txt2)):
                cv2.putText(img, s, (24, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 4, cv2.LINE_AA)
                cv2.putText(img, s, (24, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2, cv2.LINE_AA)
            cv2.putText(img, "sim-to-sim: real deploy controller + unitree_mujoco (re-rendered from logged state)",
                        (24, H - 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (40, 40, 40), 1, cv2.LINE_AA)
            ff.stdin.write(img.tobytes())
        ff.stdin.close()
        ff.wait()
        print(f"clip {path}")
