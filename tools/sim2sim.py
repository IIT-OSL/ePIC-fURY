"""Sim-to-sim (Sprint 3, checklist row 7): the REAL deploy controller (deploy/go2/build/go2_ctrl, same binary sources,
config, deploy.yaml and policy.onnx as on the robot) driving unitree_mujoco over DDS on the loopback interface.
Nothing here talks to the real robot: every process is started with interface "lo".

What it does
  1. Flat scene: deploy/sim2sim/mjcf/scene_flat.xml (unitree_mujoco's go2 scene.xml without its boxes/stairs, which sit
     in the walking path; go2.xml and its meshes are symlinked unchanged from external/unitree_mujoco).
  2. Virtual Xbox gamepad (Linux uinput, python-evdev) -> /dev/input/jsN. unitree_mujoco reads it as the Unitree
     wireless remote (use_joystick: 1, xbox layout) and puts it into LowState.wireless_remote, exactly the field the
     controller reads on the robot. So FSM transitions (LT+A, start, LT+B) and velocity commands (sticks) go through the
     same code path as the real remote.
  3. unitree_mujoco runs from a copy in deploy/sim2sim/bin/ so it reads OUR deploy/sim2sim/config.yaml (it loads
     <bin>/../config.yaml); upstream files are not edited. Display: a private Xvfb (default :3), never the desktop.
  4. Processes: unitree_mujoco (-n lo, domain 0), go2_sim_monitor (ground-truth pose/velocity, 100 Hz), go2_ctrl --network lo
     (writes its per-step CSV log), ffmpeg screen capture of the whole GUI session.
  5. Script: passive 3 s -> LT+A (FixStand) 4 s -> start (policy) -> stand 10 s -> each eval command 12 s, 3 s zero
     command between -> LT+B (passive) 3 s. Phases are written to events.csv.
Afterwards run tools/sim2sim_analyze.py on the output folder (metrics, loop timing, per-command chase-camera clips).

Usage (env_isaaclab for python-evdev; from the repo root):
  python tools/sim2sim.py --out results/sim2sim
"""

import argparse
import csv
import glob
import os
import shutil
import signal
import subprocess
import sys
import time

import evdev
from evdev import AbsInfo, UInput, ecodes as e

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MJ_SRC = os.path.join(ROOT, "external/unitree_mujoco")
SIMDIR = os.path.join(ROOT, "deploy/sim2sim")
CTRL = os.path.join(ROOT, "deploy/go2/build/go2_ctrl")
MON = os.path.join(ROOT, "deploy/go2/build/go2_sim_monitor")

COMMANDS = [  # name, vx, vy, wz, seconds   (CLAUDE.md eval protocol; "stand" is the zero-command phase)
    ("stand", 0.0, 0.0, 0.0, 10.0),
    ("walk_0.5", 0.5, 0.0, 0.0, 12.0),
    ("walk_1.0", 1.0, 0.0, 0.0, 12.0),
    ("backward_-0.5", -0.5, 0.0, 0.0, 12.0),
    ("sidestep_0.3", 0.0, 0.3, 0.0, 12.0),
    ("turn_0.8", 0.0, 0.0, 0.8, 12.0),
]
SETTLE_S = 3.0
AX = 32767

ap = argparse.ArgumentParser()
ap.add_argument("--out", default=os.path.join(ROOT, "results/sim2sim"))
ap.add_argument("--display", default=":3")
ap.add_argument("--gui_video", action="store_true",
                help="screen-capture the MuJoCo window (stays black on Xvfb with software GL; clips come from sim2sim_analyze.py)")
ap.add_argument("--aarch64_bundle", default="",
                help="run the aarch64 robot bundle's go2_ctrl (emulated, docker arm64, host network, interface lo) instead "
                     "of the x86 build, e.g. dist/go2_robot_bundle_aarch64")
ap.add_argument("--mj_joint", default="",
                help="DIAGNOSTIC ONLY: override go2.xml default joint params in a generated copy, e.g. "
                     "'damping=0 armature=0 frictionloss=0' (upstream: damping 0.1, armature 0.01, frictionloss 0.2)")
args = ap.parse_args()
OUT = os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)


def log(msg):
    print(f"[sim2sim {time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- 1. flat scene + sim folder
def make_scene():
    mj = os.path.join(SIMDIR, "mjcf")
    os.makedirs(mj, exist_ok=True)
    for name in ("go2.xml", "assets"):
        link = os.path.join(mj, name)
        target = os.path.relpath(os.path.join(MJ_SRC, "unitree_robots/go2", name), mj)
        if not os.path.islink(link):
            os.symlink(target, link)
    src = open(os.path.join(MJ_SRC, "unitree_robots/go2/scene.xml")).read()
    if args.mj_joint:  # diagnostic variant: generated copy of go2.xml with other default joint parameters
        robot = open(os.path.join(MJ_SRC, "unitree_robots/go2/go2.xml")).read()
        old = '<joint axis="0 1 0" damping="0.1" armature="0.01" frictionloss="0.2"/>'
        assert old in robot, "go2.xml default joint line changed upstream"
        kv = dict(x.split("=") for x in args.mj_joint.split())
        vals = {"damping": "0.1", "armature": "0.01", "frictionloss": "0.2", **kv}
        new = f'<joint axis="0 1 0" damping="{vals["damping"]}" armature="{vals["armature"]}" frictionloss="{vals["frictionloss"]}"/>'
        open(os.path.join(mj, "go2_variant.xml"), "w").write(
            f"<!-- ePIC fURY DIAGNOSTIC copy of go2.xml: {old} -> {new} -->\n" + robot.replace(old, new))
        src = src.replace('<include file="go2.xml"/>', '<include file="go2_variant.xml"/>')
    lines = [ln for ln in src.splitlines() if not ln.strip().startswith('<geom pos=')]  # drop boxes / stairs
    scene = "\n".join(lines)
    scene = scene.replace('<mujoco model="go2 scene">',
                          '<!-- ePIC fURY: generated by tools/sim2sim.py from external/unitree_mujoco/unitree_robots/go2/'
                          'scene.xml with the obstacle geoms removed (flat floor only). -->\n<mujoco model="go2 flat scene">')
    path = os.path.join(mj, "scene_flat_variant.xml" if args.mj_joint else "scene_flat.xml")
    open(path, "w").write(scene + "\n")
    os.makedirs(os.path.join(SIMDIR, "bin"), exist_ok=True)
    shutil.copy2(os.path.join(MJ_SRC, "simulate/build/unitree_mujoco"), os.path.join(SIMDIR, "bin/unitree_mujoco"))
    return path


def write_sim_config(scene, js):
    cfg = f"""# ePIC fURY sim-to-sim config for unitree_mujoco (written by tools/sim2sim.py; upstream: external/unitree_mujoco/simulate/config.yaml)
# Differences from upstream: domain_id 0 (go2_ctrl uses 0), use_joystick 1 with our virtual gamepad, flat scene, no scene printout.
robot: "go2"
robot_scene: "{scene}"
domain_id: 0
interface: "lo"
idl_type: -1
use_joystick: 1
joystick_type: "xbox"
joystick_device: "{js}"
joystick_bits: 16
print_scene_information: 0
enable_elastic_band: 0
"""
    open(os.path.join(SIMDIR, "config.yaml"), "w").write(cfg)
    shutil.copy2(os.path.join(SIMDIR, "config.yaml"), os.path.join(OUT, "mujoco_config.yaml"))


# ---------------------------------------------------------------- 2. virtual gamepad
class Pad:
    """Xbox-layout pad. joydev numbers buttons/axes by event code, which gives exactly unitree_mujoco's XBoxJoystick
    indices: buttons A0 B1 X2 Y3 LB4 RB5 back6 start7; axes lx0 ly1 LT2 rx3 ry4 RT5 dpadX6 dpadY7."""

    def __init__(self):
        stick = AbsInfo(value=0, min=-AX, max=AX, fuzz=0, flat=0, resolution=0)
        trig = AbsInfo(value=0, min=0, max=1023, fuzz=0, flat=0, resolution=0)
        hat = AbsInfo(value=0, min=-1, max=1, fuzz=0, flat=0, resolution=0)
        cap = {
            e.EV_KEY: [e.BTN_SOUTH, e.BTN_EAST, e.BTN_NORTH, e.BTN_WEST, e.BTN_TL, e.BTN_TR,
                       e.BTN_SELECT, e.BTN_START, e.BTN_MODE],
            e.EV_ABS: [(e.ABS_X, stick), (e.ABS_Y, stick), (e.ABS_Z, trig), (e.ABS_RX, stick), (e.ABS_RY, stick),
                       (e.ABS_RZ, trig), (e.ABS_HAT0X, hat), (e.ABS_HAT0Y, hat)],
        }
        self.ui = UInput(cap, name="epic-virtual-xbox-pad", vendor=0x045E, product=0x028E, version=0x110)
        time.sleep(0.5)
        self.js = self._find_js()

    def _find_js(self):
        ev = os.path.basename(self.ui.device.path)  # eventN
        for _ in range(20):
            hits = glob.glob(f"/sys/class/input/{ev}/device/js*")
            if hits:
                return "/dev/input/" + os.path.basename(hits[0])
            time.sleep(0.1)
        raise RuntimeError("virtual pad has no /dev/input/js* node (joydev module loaded?)")

    def sticks(self, vx, vy, wz):
        # controller: vx = ly, vy = -lx, wz = -rx ; mujoco xbox: lx = ax0/32768, ly = -ax1/32768, rx = ax3/32768
        self.ui.write(e.EV_ABS, e.ABS_Y, int(round(-vx * AX)))
        self.ui.write(e.EV_ABS, e.ABS_X, int(round(-vy * AX)))
        self.ui.write(e.EV_ABS, e.ABS_RX, int(round(-wz * AX)))
        self.ui.syn()

    def combo(self, btn, with_lt):
        if with_lt:
            self.ui.write(e.EV_ABS, e.ABS_Z, 1023)
            self.ui.syn()
            time.sleep(0.3)
        self.ui.write(e.EV_KEY, btn, 1)
        self.ui.syn()
        time.sleep(0.3)
        self.ui.write(e.EV_KEY, btn, 0)
        self.ui.syn()
        if with_lt:
            time.sleep(0.1)
            self.ui.write(e.EV_ABS, e.ABS_Z, 0)
            self.ui.syn()

    def close(self):
        self.ui.close()


# ---------------------------------------------------------------- 3. run
procs = []


def start(name, cmd, env=None, cwd=None):
    f = open(os.path.join(OUT, f"{name}.log"), "w")
    p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, cwd=cwd, start_new_session=True)
    procs.append((name, p, f))
    log(f"started {name} (pid {p.pid}): {' '.join(cmd)}")
    return p


def stop_all():
    for name, p, f in reversed(procs):
        if p.poll() is None:
            sig = signal.SIGINT if name in ("ffmpeg", "monitor", "go2_ctrl") else signal.SIGTERM
            try:
                os.killpg(p.pid, sig)
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                os.killpg(p.pid, signal.SIGKILL)
        f.close()


def main():
    for p in (CTRL, MON):
        if not os.access(p, os.X_OK):
            sys.exit(f"missing {p}: build deploy/go2 first")
    if any(subprocess.run(["pgrep", "-x", n], capture_output=True).stdout.strip() for n in ("go2_ctrl", "unitree_mujoco")):
        sys.exit("another go2_ctrl / unitree_mujoco is running; stop it first")

    scene = make_scene()
    pad = Pad()
    log(f"virtual pad: {pad.js}")
    write_sim_config(scene, pad.js)

    env = dict(os.environ, DISPLAY=args.display)
    xvfb = None
    if not os.path.exists(f"/tmp/.X11-unix/X{args.display.lstrip(':')}"):
        xvfb = start("xvfb", ["Xvfb", args.display, "-screen", "0", "1280x720x24", "-nolisten", "tcp"])
        time.sleep(1.5)

    events = open(os.path.join(OUT, "events.csv"), "w", newline="")
    ev = csv.writer(events)
    ev.writerow(["wall_time", "event", "phase", "cmd_vx", "cmd_vy", "cmd_wz"])

    def mark(event, phase="", vx=0.0, vy=0.0, wz=0.0):
        ev.writerow([f"{time.time():.6f}", event, phase, vx, vy, wz])
        events.flush()
        log(f"{event} {phase} ({vx}, {vy}, {wz})")

    try:
        start("mujoco", [os.path.join(SIMDIR, "bin/unitree_mujoco")], env=env, cwd=os.path.join(SIMDIR, "bin"))
        time.sleep(4.0)
        if args.gui_video:
            start("ffmpeg", ["ffmpeg", "-y", "-loglevel", "error", "-f", "x11grab", "-framerate", "30",
                             "-video_size", "1280x720", "-i", args.display, "-c:v", "libx264", "-preset", "veryfast",
                             "-pix_fmt", "yuv420p", os.path.join(OUT, "gui_session.mp4")])
        start("monitor", [MON, "lo", os.path.join(OUT, "monitor.csv"), "900"])
        if args.aarch64_bundle:
            bundle = os.path.abspath(args.aarch64_bundle)
            logdir = os.path.join(bundle, "logs")
            ctrl_cmd = ["docker", "run", "--rm", "--init", "--platform", "linux/arm64", "--network", "host",
                        "--user", f"{os.getuid()}:{os.getgid()}", "-v", f"{bundle}:/b", "ubuntu:20.04",
                        "/b/bin/go2_ctrl", "--network", "lo"]
        else:
            logdir = os.path.join(ROOT, "deploy/go2/logs")
            ctrl_cmd = [CTRL, "--network", "lo"]
        ctrl_logs_before = set(glob.glob(os.path.join(logdir, "*.csv")))
        start("go2_ctrl", ctrl_cmd, cwd=os.path.dirname(CTRL))
        time.sleep(6.0 if args.aarch64_bundle else 0.0)  # emulated start-up is slower
        time.sleep(3.0)

        mark("phase", "passive")
        time.sleep(3.0)
        pad.combo(e.BTN_SOUTH, with_lt=True)   # LT + A -> FixStand
        mark("phase", "fixstand")
        time.sleep(4.0)
        pad.combo(e.BTN_START, with_lt=False)  # start -> Velocity (policy)
        for name, vx, vy, wz, dur in COMMANDS:
            pad.sticks(vx, vy, wz)
            mark("phase", name, vx, vy, wz)
            time.sleep(dur)
            pad.sticks(0, 0, 0)
            mark("phase", "settle")
            time.sleep(SETTLE_S)
        pad.combo(e.BTN_EAST, with_lt=True)    # LT + B -> Passive
        mark("phase", "passive_exit")
        time.sleep(3.0)
        mark("end")
    finally:
        events.close()
        stop_all()
        pad.close()
        new = sorted(set(glob.glob(os.path.join(logdir, "*.csv"))) - ctrl_logs_before) \
            if "ctrl_logs_before" in locals() else []
        for p in new:
            shutil.copy2(p, os.path.join(OUT, "controller_" + os.path.basename(p)))
            log(f"controller CSV log: {p} (copied to {OUT})")
    open(os.path.join(OUT, "run_cmd.txt"), "w").write(" ".join(sys.argv) + f"\n# scene: {scene}\n")
    log(f"done -> {OUT}")


if __name__ == "__main__":
    main()
