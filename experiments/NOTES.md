# Errors and fixes

One entry per problem. Newest at the bottom.

<!--
## YYYY-MM-DD: short title
- What I was doing:
- Error (exact line):
- Cause:
- Fix:
-->

## 2026-11-20: list_envs.py rejects --headless
- What I was doing: Sprint 0 smoke test, `./isaaclab.sh -p scripts/environments/list_envs.py --headless`
- Error (exact line): `list_envs.py: error: unrecognized arguments: --headless`
- Cause: in Isaac Lab 2.3.2 list_envs.py hard-codes `AppLauncher(headless=True)` and only accepts `--keyword`.
- Fix: run without the flag: `./isaaclab.sh -p scripts/environments/list_envs.py --keyword Go2`

## 2026-11-20: list_envs.py prints no table when output goes to a file
- What I was doing: same command, stdout redirected to a log file
- Error (exact line): none; exit code 0 but the environment table is missing from the log
- Cause: stdout is block-buffered when redirected, and `simulation_app.close()` exits the process before the buffer is flushed.
- Fix: set `PYTHONUNBUFFERED=1` (or pass `python -u`) whenever an Isaac Lab script's output is tee'd/redirected.

## 2026-11-20: GPU in use by another user's job before Sprint 1 launch
- What I was doing: pre-launch `nvidia-smi` check before the Sprint 1 smoke test.
- Error (exact line): none; `nvidia-smi` showed `/shared/miniforge3/bin/python3.13 ... neuralbench eeg image ...` (user `yenuli`) at 91% util, 574 W.
- Cause: the workstation is shared; other users train on the same RTX 5090.
- Fix: did not launch until the GPU was idle (the job ended a few minutes later). `scripts/run_baseline.sh` now checks
  `nvidia-smi --query-compute-apps` before each seed and waits (5 min polls) while any compute process other than `sunshine` is on the GPU.

## 2026-11-20: pandas not installed in env_isaaclab
- What I was doing: planning tools/tb_to_csv.py and tools/plot_curves.py.
- Error (exact line): `ModuleNotFoundError: No module named 'pandas'`
- Cause: Isaac Lab's env does not ship pandas.
- Fix: tools use only the csv module, numpy, matplotlib and tensorboard (all present). No install needed.

## 2026-11-20: playback loaded model_50.pt instead of the final model_299.pt
- What I was doing: Sprint 1 Step 4, `scripts/run_play.sh` on the three baseline runs.
- Error (exact line): `[run_play] ... baseline_flat_seed42_20261120-0930 <- model_50.pt` (no crash; wrong checkpoint picked silently)
- Cause: the script picked the latest checkpoint with `ls $LOGDIR/model_*.pt | sort -t_ -k2 -n`. The full path contains other
  underscores (`unitree_go2_flat`, `baseline_seed42_...`), so field 2 was not the iteration number and the numeric sort was meaningless.
- Fix: sort on the file name only: `ls model_*.pt | sort -V | tail -n 1` inside the log dir. Wrong videos/exports (from model_50)
  moved to `experiments/_archive/play_wrong_ckpt_model50/` (not deleted), playback re-run on model_299.pt.
  Lesson: always print and check which checkpoint a play/eval script loaded.

## 2026-11-20: git.txt shows a different Isaac Lab tag name than README
- What I was doing: checking git.txt of the baseline runs.
- Error (exact line): `isaaclab: training-checkpoints-develop-17-g858234d06e 858234d06e...` (README says `v2.3.2-32-g858234d06e`)
- Cause: `git describe --tags` picks the nearest tag of any name; Isaac Lab has a non-release tag `training-checkpoints-develop` closer to HEAD.
- Fix: none needed for the recorded runs (same commit 858234d06e, which is what matters). run_baseline.sh now uses
  `git describe --tags --match "v*"` so future git.txt files show the release tag.

## 2026-11-27: unitree_rl_lab scripts are written for an older rsl-rl
- What I was doing: Sprint 2 install, reading unitree_rl_lab (commit 4960b84) before training.
- Error (exact line): none run yet; found by reading the code. Its `BasePPORunnerCfg` uses the legacy `policy=RslRlPpoActorCriticCfg(...)`,
  and its `scripts/rsl_rl/train.py` builds `OnPolicyRunner` without converting it. rsl-rl 5.0.1 reads `cfg["actor"]` (ppo.py:477), so it would fail.
  Its `play.py` exports via `runner.alg.policy` / `runner.alg.actor_critic`, which do not exist in rsl-rl >= 4.
- Cause: unitree_rl_lab targets Isaac Lab 2.3.0 with rsl-rl 2.x/3.x; we have Isaac Lab 2.3.2 with rsl-rl-lib 5.0.1.
- Fix: our own copies `scripts/unitree_rl_lab/url_train.py` and `url_play.py` that call Isaac Lab's `handle_deprecated_rsl_rl_cfg`
  (and `handle_deprecated_rsl_rl_checkpoint` in play) and export with `runner.export_policy_to_jit/onnx`. Upstream files untouched.
  Verified: 10-iteration train and play/export both exit 0 (`experiments/_smoke_url_go2_20261127/`).

## 2026-11-27: url_play.py import error (pretrained_checkpoint moved)
- What I was doing: play/export test of the smoke checkpoint with the new play wrapper.
- Error (exact line): `ModuleNotFoundError: No module named 'isaaclab.utils.pretrained_checkpoint'`
- Cause: in Isaac Lab 2.3.2 the module lives in `isaaclab_rl.utils.pretrained_checkpoint` (unitree_rl_lab was written for 2.3.0).
- Fix: import from `isaaclab_rl.utils.pretrained_checkpoint` in `scripts/unitree_rl_lab/url_play.py`. Failed log kept as `play_fail1.log`.

## 2026-11-27: unitree_rl_lab.sh -i not used
- What I was doing: installing unitree_rl_lab.
- Error (exact line): none (not run). `git-lfs` is not installed, `ISAACLAB_PATH` is unset, and the script overwrites
  `$CONDA_PREFIX/etc/conda/activate.d/setenv.sh` and runs `activate-global-python-argcomplete` (changes the user's shell setup).
- Fix: installed with `pip install -e external/unitree_rl_lab/source/unitree_rl_lab` only (pulled in `argcomplete 3.8.0`, the package's one
  dependency). Go2 USD downloaded with `huggingface_hub.snapshot_download(..., allow_patterns=["Go2/*"])` (19 MB), no git-lfs needed.

## 2026-11-27: no X display for the Isaac Sim GUI (Wayland-only desktop)
- What I was doing: relaunching the seed-42 own-policy run with the GUI (Daham asked to watch it in the sim instead of headless).
- Error (exact line): none yet; `DISPLAY` was empty, `XDG_SESSION_TYPE=wayland`, gnome-shell runs with `--no-x11`, and `/tmp/.X11-unix/` held only GDM's
  sockets (X1024, X1025). Isaac Sim's Kit window needs X11.
- Cause: Ubuntu 26.04 GNOME session without Xwayland; the old TurboVNC display `:1` (Docker-era setup) was not running.
- Fix: start a windowed (rootful) Xwayland on the desktop, in tmux window `epic:display`:
  `XDG_RUNTIME_DIR=/run/user/1001 WAYLAND_DISPLAY=wayland-0 Xwayland :2 -decorate -geometry 1900x1000 -noreset`,
  then run Isaac Sim with `DISPLAY=:2`. The "Isaac Sim 5.1.0" window opened on the DP-1 monitor; training speed with the GUI is ~2.95 s/iteration
  (vs ~2.05 s headless). `run_own.sh` ignores Xwayland in its GPU-busy check.
- Also: the first headless launch (stopped with Ctrl-C after ~1 min, 0 iterations) was logged by run_own.sh as "ok". Folder moved to
  `experiments/_archive/own_flat_seed42_20261127-1029_aborted_headless`, README row corrected, and run_own.sh now marks a run
  "incomplete (N/3000)" when the last checkpoint is short of the target.

## 2026-11-27: Isaac Sim window does not scale inside the Xwayland frame
- What I was doing: seed-42 GUI run on Xwayland `:2`; Daham full-screened the outer window.
- Error (exact line): none; the X screen followed the outer window (xrandr showed 1717x900), but the "Isaac Sim 5.1.0" window stayed 1440x900 at 0,0.
- Cause: a rootful Xwayland has no window manager inside it, so nothing resizes, maximises or focuses client windows.
- Fix: started xfwm4 inside the display, in tmux window `epic:wm`: `DISPLAY=:2 xfwm4 --compositor=off` (no restart of Isaac Sim, training unaffected).
  Isaac Sim then has a normal title bar and can be maximised. Fallback without a WM: `DISPLAY=:2 python3 tools/x_fit_window.py` (resizes the
  window to the screen once a second). Cleaner long-term option: log into an X11 session (Xfce/MATE are installed); GNOME 50 here runs `--no-x11`.

## 2026-11-27: seed-42 GUI training froze at iteration 178
- What I was doing: seed-42 GUI run, while Daham moved the camera in the viewport.
- Error (exact line): none; the log stopped at `Learning iteration 178/3000` at 10:50:36, GPU at 6%, process alive (state R, ~244% CPU). The last log lines
  were `[carb.windowing-glfw.gamepad] Joystick with unknown remapping detected ... Pen passthrough / Touch passthrough` (remote-desktop input devices appearing).
- Cause: the simulation timeline was paused (Space bar or the pause button toggles Play/Pause in Isaac Sim). While paused, Isaac Lab keeps rendering and waits,
  so training stalls without an error.
- Fix: Daham pressed Play; training resumed (iteration 184 at 10:56), no data lost. Lesson: in a GUI training run do not press Space / Pause / Stop.

## 2026-11-27: GUI training froze a second time; switched to headless + live checkpoint viewer
- What I was doing: seed-42 GUI run, after the first pause had been cleared.
- Error (exact line): none; stuck at `Learning iteration 184/3000` from 10:55:35, GPU ~8%.
- Cause: the sim was paused again (Space / pause button); a GUI training run stalls whenever its timeline is paused.
- Fix: stopped the GUI run (archived as `_archive/own_flat_seed42_20261127-1036_stopped_gui`, checkpoints model_0/model_100 kept), restarted
  all 4 runs headless (`run_own_20261127-1108.log`), and added `tools/watch_ckpt.py`: a separate Isaac Sim window that plays the newest checkpoint
  (16 robots, plain floor, 2.5 m apart) and reloads every time training saves one. `run_own.sh`'s GPU check ignores this viewer.

## 2026-11-27: training script started by mistake (my error)
- What I was doing: testing the new `gpu_busy()` function in `run_own.sh`.
- Error (exact line): none; the check command `source scripts/run_own.sh` ran the whole script, which started a headless seed-42 run.
- Cause: sourcing the script executes it; only the function should have been loaded.
- Fix: stopped it within ~2 min (51 iterations), folder archived as `_archive/own_flat_seed42_20261127-1104_accidental_start`, README row added.
  Function then tested by extracting it with `sed -n '/^gpu_busy()/,/^}/p'` into a scratch file.

## 2026-11-27: Xwayland :2 window closed, viewer had no display
- What I was doing: starting `tools/watch_ckpt.py` on `DISPLAY=:2`.
- Error (exact line): `xwininfo: error: unable to open display ":2"`
- Cause: the Xwayland process ended cleanly at ~11:11 (socket /tmp/.X11-unix/X2 gone, no error in its log), which is what happens when its outer
  window is closed; xfwm4 exited with it. Headless training was not affected.
- Fix: restarted Xwayland (`epic:display`), xfwm4 (`epic:wm`) and the viewer (`epic:watch`). Closing the Xwayland window again only stops the viewer.

## 2026-11-27: unitree_rl_lab command curriculum never widened (stuck at ±0.1 m/s)
- What I was doing: seed-42 own-policy run on `Unitree-Go2-Velocity`, 3,000 iterations planned.
- Error (exact line): none; `Curriculum/lin_vel_cmd_levels: 0.1000` for all 824 iterations (15 checks), while
  `Episode_Reward/track_lin_vel_xy: 1.4515` was already above the widening threshold (0.8 × weight 1.5 = 1.2) since about iteration 100.
- Cause: `lin_vel_cmd_levels` (unitree_rl_lab `tasks/locomotion/mdp/curriculums.py`) only runs when `common_step_counter % max_episode_length == 0`,
  and averages the tracking reward over just the envs that reset on that exact step, about 4 of 4,096. After the randomised first episode
  these are mostly the same envs each time, and their friction/mass are fixed at startup, so a few unlucky envs keep the mean under 1.2.
  Unitree trains 50,000 iterations, where this matters less; with 3,000 the policy would only ever train speeds up to 0.1 m/s.
- Fix: new task `Unitree-Go2-Velocity-FullCmd` (our repo, `scripts/unitree_rl_lab/epic_tasks/`), with full command limits from the start and the curriculum removed,
  approved by Daham. Resolved env.yaml/agent.yaml/deploy.yaml diffed against the audited task: only those two settings differ.
  5-iteration smoke test `experiments/_smoke_fullcmd_20261127/` ok. Stuck run archived: `_archive/own_flat_seed42_20261127-1108_curriculum_stuck`.
  All 4 runs restarted at 11:42 (`run_own_20261127-1142.log`).

## 2026-11-27: eval.py crashed after the first condition (inference tensor)
- What I was doing: first test of `tools/eval.py` on own_flat_seed42.
- Error (exact line): `RuntimeError: Inplace update to inference tensor outside InferenceMode is not allowed.`
- Cause: the policy steps ran inside `torch.inference_mode()`, but `env.reset()` for the next condition ran outside it,
  and the reset writes in place into buffers created during inference mode.
- Fix: run `env.reset()` inside `torch.inference_mode()` as well. Re-run gave identical numbers for the first condition.


## 2026-11-30: Go2 deploy controller build (/s3-build-deploy), fixes recorded in the build files
- What I was doing: building unitree_rl_lab's Go2 controller (`deploy/robots/go2`), unitree_sdk2 and unitree_mujoco on the workstation
  (`scripts/setup_deploy.sh`). The failing logs of that first build were not kept; the error lines below are the ones quoted in the
  fixes (`deploy/go2/CMakeLists.txt`, `scripts/setup_deploy.sh`).
- Error 1: `No rule to make target .../thirdparty/onnxruntime-linux-x64-1.22.0/lib/libonnxruntime.so`. Cause: the repo ships only
  `libonnxruntime.so.1.22.0` (+ `.so.1`), the upstream CMakeLists links the unversioned name. Fix: our own `deploy/go2/CMakeLists.txt`
  builds the unchanged upstream sources and links the versioned file.
- Error 2: unitree_mujoco `jstest.cc` misses `#include <cstdint>` (fails with gcc >= 13; gcc 15 here). Fix: build with
  `-DCMAKE_CXX_FLAGS="-include cstdint"` instead of editing upstream.
- Error 3: apt `403 Forbidden` from the local Ubuntu mirror on single files. Fix: `setup_deploy.sh` retries with `--fix-missing`.
- Also: `config.yaml` copied to `deploy/go2/config/` with `policy_dir: policy` (upstream points at unitree's own log folder).
- Result: `experiments/deploy_smoke/setup_deploy.log` ends with `ALL OK`.

## 2026-11-30: controller must run on the Go2 itself (aarch64) - onnxruntime aarch64 download 404
- What I was doing: Daham said the controller runs on the robot, not a laptop. The bundled onnxruntime is linux-x64 only.
- Error (exact line): `curl: (22) The requested URL returned error: 404` for
  `https://github.com/microsoft/onnxruntime/releases/download/v1.22.0/onnxruntime-linux-aarch64-1.22.0.tgz`
  (the whole `microsoft/onnxruntime` GitHub repo returned 404 / "Could not resolve to a Repository").
- Fix: took `runtimes/linux-arm64/native/libonnxruntime.so` from Microsoft's official NuGet package `Microsoft.ML.OnnxRuntime` 1.22.0
  (api.nuget.org). Checked: the same package's linux-x64 library is byte-identical (sha256 3da6146e...) to the x64 library unitree_rl_lab
  ships. Folder `external/onnxruntime-linux-aarch64-1.22.0/` with `SOURCE.txt` (hashes). Needs glibc >= 2.27.

## 2026-11-30: arm64 emulation for the robot build
- What I was doing: building the aarch64 bundle in an arm64 Ubuntu 20.04 docker container.
- Error (exact line): `exec /usr/bin/bash: exec format error` (no binfmt for arm64), then `apt-get install qemu-user-binfmt` failed with
  `403 Forbidden` (local mirror).
- Fix: `docker run --privileged --rm tonistiigi/binfmt --install arm64` (registers qemu-aarch64; lasts until reboot;
  `scripts/build_robot_bundle.sh` does it when needed).
- Then inside the container: `Failed to fetch http://ports.ubuntu.com/ubuntu-ports/dists/focal/InRelease 403 Forbidden` (intermittent; the
  same URL gave 200 from the host a minute later). Fix: container apt switched to https with the host CA bundle mounted and 8 retries.

## 2026-11-30: sim-to-sim needs our own MuJoCo folder, flat scene and a virtual gamepad
- What I was doing: running the real `go2_ctrl` against unitree_mujoco through all states (`/s3-sim2sim`).
- Problems (no error lines): (1) the controller only changes state from remote buttons and takes velocity only from the sticks; no
  physical gamepad here, and `/dev/input/js0` is already another input device; (2) unitree_mujoco reads `config.yaml` next to its binary
  (editing it = editing upstream); (3) its go2 `scene.xml` has boxes/stairs at x = 1.2-3.2 m, in the walking path; (4) unitree_mujoco
  replaces MuJoCo's key handler, so the camera cannot be switched to follow the robot; (5) xdotool not installable (mirror 403).
- Fix: `tools/sim2sim.py`: virtual Xbox pad via uinput (python-evdev; joydev numbers it exactly like unitree_mujoco's XBoxJoystick),
  a copy of the simulator binary in `deploy/sim2sim/bin/` reading our `deploy/sim2sim/config.yaml`, a generated flat scene, a private
  Xvfb. Videos: `tools/sim2sim_analyze.py` re-renders each phase with a chase camera from the logged MuJoCo state
  (`go2_sim_monitor`, 100 Hz). The Xvfb screen capture of the MuJoCo window stayed black (software GL), kept as
  `results/sim2sim_run1_synclogger/gui_session.mp4`.
- Also my error: the "another go2_ctrl is running" check (`pgrep -f`) matched its own shell command line; changed to `pgrep -x`.

## 2026-11-30: policy loop stalls of 154 ms and 97 ms in the first sim-to-sim run
- What I was doing: first sim-to-sim run with the first version of the CSV logger.
- Error (exact line): none; controller log `period_ms` 154.04 at t = 68.21 s and 96.55 at t = 73.22 s, each followed by 4-7 steps of
  ~0.03 ms (the upstream loop catches up because `sleep_until` keeps the old schedule).
- Cause: not proven. Inference is 0.03 ms. Candidate: my logger wrote the file with stdio inside the policy thread (`write()` every ~4 rows).
- Fix: logger rewritten: the policy thread only formats the row (log_ms column, ~0.01 ms); a writer thread writes every 200 ms.
  Re-run: 4431 steps, period max 21.9 ms, std 0.06 ms, 0 periods > 25 ms. First run kept: `results/sim2sim_run1_synclogger/`.

## 2026-11-30: MuJoCo tracks ~25 % slower than commanded (not a deploy bug)
- What I was doing: sim-to-sim analysis.
- Error (exact line): none; MuJoCo measured vx 0.37 / 0.84 / -0.35 for commands 0.5 / 1.0 / -0.5, vy 0.17 for 0.3, wz 0.45 for 0.8
  (Isaac Lab eval of the same policy: RMSE 0.04-0.07 m/s, 0.07 rad/s).
- Checked: commands reach the controller exactly (CSV `cmd_*` = 0.5 / 1.0 / ...); MuJoCo runs in real time (distance / wall time = velocity
  sensor, factor 1.00); golden test passes, so it is not the controller. No falls, tilt < 3 deg, loop 50 Hz.
- Diagnostic: unitree_mujoco's go2.xml adds joint frictionloss 0.2, damping 0.1, armature 0.01 (training: friction 0.01). With these set to 0
  (`--mj_joint`, `results/sim2sim_diag_no_joint_friction/`): walk 1.0 -> 0.90 m/s, turn -> 0.51 rad/s. Only part of the gap; the rest is the
  MuJoCo vs PhysX contact/actuator model. Nothing changed in training or deploy settings. Expect slower-than-commanded on the robot too.

## 2026-11-30: reportlab install upgraded Pillow in env_isaaclab (my error, reverted)
- What I was doing: `pip install reportlab` for the printable sheets.
- Error (exact line): `isaaclab 0.54.4 requires pillow==11.3.0, but you have pillow 13.0.0 which is incompatible.`
- Fix: `pip install pillow==11.3.0` straight away; reportlab works for text/tables without the newer Pillow (it only declares >=13).
  Other packages added to env_isaaclab on 30 Nov (no pinned package changed): evdev 2.0.0, onnxruntime 1.22.0 (+coloredlogs, humanfriendly,
  flatbuffers), mujoco 3.3.6 (+etils, glfw, pyopengl), reportlab 5.1.2. (psutil/typing_extensions pin warnings date from July, not from today.)

## 2026-12-01: aarch64 bundle aborts at start-up under emulation (qemu-user), not a bundle bug
- What I was doing: testing `dist/go2_robot_bundle_aarch64` in a clean arm64 Ubuntu 20.04 container (qemu-user on the x86 workstation).
- Error (exact line): `/opt/rh/gcc-toolset-14/root/usr/include/c++/14/bits/stl_vector.h:1130: ... operator[](size_type) [with _Tp = unsigned int ...]: Assertion '__n < this->size()' failed.`
  then `qemu: uncaught target signal 5 (Trace/breakpoint trap) - core dumped`; the process then hangs (0 % CPU, `timeout` cannot kill it; `docker kill` does).
- Cause: onnxruntime 1.22 `CPUIDInfo::ArmLinuxInit` (cpuid_info.cc) sizes `core_uarchs_` by cpuinfo's core count and indexes it by
  each processor's Linux CPU id. qemu-user passes the HOST's /sys/devices/system/cpu (i9-14900K, SMT, 32 CPU ids) -> id > core count.
  Hiding the topology gives `Error in cpuinfo: failed to parse the list of possible processors` instead.
- Fix (test only): bind-mount an Orin-like topology (8 cores, no SMT, ids 0-7) over /sys/devices/system/cpu and /proc/cpuinfo in the test
  container: `go2_ctrl --version` then runs (rc 0). `scripts/build_robot_bundle.sh` does this in its test step. A Jetson Orin has no SMT
  and contiguous core ids, so the real robot does not hit this; `selftest/selftest.sh` on the robot is the real check.
- Also found my bug: `selftest.sh` used its own folder as the bundle root (`/b/selftest/bin/...: No such file or directory`) and its
  library check passed for a missing binary. Fixed (root = parent folder; missing binary = FAIL).
