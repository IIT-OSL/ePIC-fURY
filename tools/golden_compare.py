"""Golden test, step 2 (Sprint 3, checklist row 6): compare Isaac Lab actions with the deploy-side policy.

Three comparisons on the steps recorded by tools/golden_record.py:
  A. python onnxruntime 1.22.0 on the recorded Isaac Lab input vectors vs the Isaac Lab (torch) actions
     -> is the exported policy.onnx the same network as the checkpoint?
  B. controller C++ path (deploy/go2 build/go2_golden: deploy.yaml + ObservationManager + OrtRunner + JointPositionAction)
     on the recorded RAW states: rebuilt input vector vs the Isaac Lab input vector
     -> same term order, scales, clips, projected gravity, joint order, last-action buffer, command path?
  C. same C++ run: actions vs the Isaac Lab actions, and joint targets vs action*0.25 + default (Isaac order)
Pass: max |diff| <= 1e-4 for A and C (and B).

Usage (env_isaaclab, any folder):
  python tools/golden_compare.py --golden experiments/golden/golden.npz --policy deploy/go2/policy \
      --harness deploy/go2/build/go2_golden --report experiments/golden/golden_report.md
  (--harness can be given more than once, e.g. also the aarch64 build run through a wrapper script)
"""

import argparse
import os
import subprocess
import tempfile

import numpy as np
import onnxruntime as ort

TOL = 1e-4

ap = argparse.ArgumentParser()
ap.add_argument("--golden", required=True)
ap.add_argument("--policy", required=True, help="policy dir with params/deploy.yaml and exported/policy.onnx")
ap.add_argument("--harness", action="append", default=[], help="go2_golden executable (or wrapper); repeatable")
ap.add_argument("--report", required=True)
args = ap.parse_args()

g = np.load(args.golden)
obs, act = g["obs"], g["action"]
n = len(obs)
lines = []


def stat(name, a, b):
    d = np.abs(a.astype(np.float64) - b.astype(np.float64))
    ok = d.max() <= TOL
    lines.append(f"| {name} | {d.max():.2e} | {d.mean():.2e} | {'PASS' if ok else 'FAIL'} |")
    return ok


lines += [
    "# Golden test (checklist row 6)",
    "",
    f"- Golden file: `{args.golden}` ({n} consecutive policy steps, 1 env, command vx = {g['cmd'][:,0].mean():.2f} m/s, "
    f"observation noise off)",
    f"- Checkpoint: `{g['checkpoint']}`",
    f"- Deploy policy dir: `{args.policy}` (the files the controller loads)",
    f"- Pass threshold: max |diff| <= {TOL:g}",
    "",
    "| Comparison | max abs diff | mean abs diff | Result |",
    "| --- | --- | --- | --- |",
]

# A. python onnxruntime on recorded inputs
sess = ort.InferenceSession(os.path.join(args.policy, "exported", "policy.onnx"))
inp = sess.get_inputs()[0].name
onnx_act = np.stack([sess.run(None, {inp: o[None].astype(np.float32)})[0][0] for o in obs])
all_ok = stat("A. ONNX (python onnxruntime) action vs Isaac Lab action", onnx_act, act)

# B/C. controller C++ path
state = np.concatenate([g["gyro"], g["quat"], g["q"], g["dq"], g["cmd"]], axis=1)
default = g["default_joint_pos"]
with tempfile.TemporaryDirectory() as td:
    sp = os.path.join(td, "state.csv")
    np.savetxt(sp, state, delimiter=",", fmt="%.9g")
    for h in args.harness:
        op = os.path.join(td, "out.csv")
        r = subprocess.run([h, os.path.abspath(args.policy), sp, op], capture_output=True, text=True)
        if r.returncode != 0:
            lines.append(f"| {h}: harness failed (exit {r.returncode}) | | | FAIL |")
            lines.append(f"\n```\n{r.stdout}\n{r.stderr}\n```\n")
            all_ok = False
            continue
        out = np.loadtxt(op, delimiter=",", ndmin=2)
        k = obs.shape[1]
        c_obs, c_act, c_tgt = out[:, :k], out[:, k:k + 12], out[:, k + 12:k + 24]
        tag = os.path.basename(h)
        all_ok &= stat(f"B. {tag}: rebuilt input vector vs Isaac Lab input", c_obs, obs)
        # per-term breakdown for B
        terms = [("base_ang_vel", 3), ("projected_gravity", 3), ("velocity_commands", 3),
                 ("joint_pos_rel", 12), ("joint_vel_rel", 12), ("last_action", 12)]
        i0 = 0
        for name, w in terms:
            d = np.abs(c_obs[:, i0:i0 + w] - obs[:, i0:i0 + w]).max()
            lines.append(f"|   B. {name} (cols {i0}-{i0 + w - 1}) | {d:.2e} | | {'PASS' if d <= TOL else 'FAIL'} |")
            i0 += w
        all_ok &= stat(f"C. {tag}: action vs Isaac Lab action", c_act, act)
        all_ok &= stat(f"C. {tag}: joint target vs Isaac Lab action*0.25 + default", c_tgt, act * 0.25 + default)
        lines.append(f"|   ({r.stdout.strip()}) | | | |")

lines += ["", f"**Overall: {'PASS' if all_ok else 'FAIL'}**", ""]
os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
open(args.report, "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
