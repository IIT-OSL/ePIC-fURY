"""Printable WSO2 sheets (Sprint 3, /s3-print-sheets): slides/wso2_sheets.pdf, A4, black on white.

Pages: 1 verification checklist (7 rows, workstation results filled in) | 2 physical test protocol (abort rule boxed) |
3 trial sheet (30 rows) | 4 bring list + robot command card.
Usage (env_isaaclab): python tools/make_wso2_sheets.py [--out slides/wso2_sheets.pdf]
"""

import argparse
import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ap = argparse.ArgumentParser()
ap.add_argument("--out", default=os.path.join(ROOT, "slides/wso2_sheets.pdf"))
args = ap.parse_args()

H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=16, leading=20, spaceAfter=4)
H2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11.5, leading=14, spaceBefore=6, spaceAfter=3)
P = ParagraphStyle("p", fontName="Helvetica", fontSize=9, leading=11.5)
S = ParagraphStyle("s", fontName="Helvetica", fontSize=8, leading=10)
SB = ParagraphStyle("sb", parent=S, fontName="Helvetica-Bold")
MONO = ParagraphStyle("m", fontName="Courier", fontSize=8.5, leading=11)
BOX = ParagraphStyle("box", fontName="Helvetica-Bold", fontSize=11, leading=15)

GRID = [("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDDDDD")), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]


def para_rows(rows, style=S, head=SB):
    return [[Paragraph(c, head if i == 0 else style) for c in r] for i, r in enumerate(rows)]


def header(title):
    return [Paragraph(title, H1),
            Paragraph("ePIC fURY - Unitree Go2 Edu, PPO flat-ground blind velocity policy (seed 44, model_2999). "
                      "Date: ____________  Place: WSO2  People: ______________________________", P), Spacer(1, 4 * mm)]


story = []

# ---------------------------------------------------------------- page 1: checklist
story += header("1. Sim-to-real verification checklist")
story.append(Paragraph("Rows 1-7 were run on the workstation on 30 Nov 2026 (no robot). On site: tick the on-robot "
                       "self-test (row 8) before the first controller start, initial each row.", P))
story.append(Spacer(1, 3 * mm))
rows = [["#", "Check", "How", "Pass when", "Result", "Init."],
        ["1", "Joint ordering", "tools/check_deploy_cfg.py: Isaac Lab order vs joint_ids_map vs SDK motor order vs MuJoCo "
         "(12 rows)", "every policy joint maps to the same-named motor", "PASS (12/12) 30 Nov", ""],
        ["2", "Action scaling", "scale, default joint pos (offset), clip: env.yaml vs deploy.yaml",
         "scale 0.25, offsets = default pose, clip +-100 both", "PASS 30 Nov", ""],
        ["3", "Observation scaling", "6 policy terms in order, scale and clip; total size",
         "same order/scales; 45 inputs", "PASS 30 Nov", ""],
        ["4", "Control frequency", "sim dt x decimation vs controller step_dt; Kp/Kd per joint",
         "0.005 x 4 = 0.02 s = step_dt; Kp 25, Kd 0.5 all joints", "PASS 30 Nov", ""],
        ["5", "Policy inputs", "ONNX input/output size, input name, measurable terms only, last-action init, command ranges",
         "[1,45] -> [1,12]; no base lin. vel / height scan; ranges equal", "PASS 30 Nov", ""],
        ["6", "Golden test", "200 Isaac Lab steps through the controller's own C++ obs + ONNX + action code",
         "max |diff| <= 1e-4", "PASS 2.7e-6 30 Nov; aarch64 build: see row 8", ""],
        ["7", "Sim-to-sim", "real go2_ctrl vs unitree_mujoco (flat), all states + 6 eval commands via remote path",
         "stands, walks 0.5, turns, no shaking, no fall", "PASS (no fall, loop 50 Hz, jitter 0.06 ms); "
         "tracks ~25 % slow, turn ~45 % slow", ""],
        ["8", "On-robot self-test", "on the Go2: ./selftest/selftest.sh (no network, no motors)",
         "prints SELFTEST PASS", "", ""]]
t = Table(para_rows(rows), colWidths=[7 * mm, 25 * mm, 55 * mm, 42 * mm, 39 * mm, 12 * mm], repeatRows=1)
t.setStyle(TableStyle(GRID + [("ROWBACKGROUNDS", (0, 8), (-1, 8), [colors.white])]))
story.append(t)
story.append(Spacer(1, 4 * mm))
story.append(Paragraph("Files: experiments/deploy_check.md (rows 1-5), experiments/golden/golden_report.md (row 6), "
                       "results/sim2sim/sim2sim_metrics.md + clips (row 7), dist/selftest_clean_container.log (row 8 "
                       "rehearsal in an arm64 Ubuntu 20.04 container).", S))
story.append(PageBreak())

# ---------------------------------------------------------------- page 2: protocol
story += header("2. Physical test protocol")
abort = Table([[Paragraph("ABORT RULE: oscillation, buzzing, a joint at its limit, or a sudden jump "
                          "&rarr; press <u>L2 + B</u> (Passive, damping) immediately. Then decide, never retry blindly.",
                          BOX)]], colWidths=[180 * mm])
abort.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 2.5, colors.black), ("TOPPADDING", (0, 0), (-1, -1), 6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
story += [abort, Spacer(1, 3 * mm)]
story.append(Paragraph(
    "<b>Start-up:</b> robot lying down or hanging. <font face='Courier'>./run_robot.sh eth0</font> switches Unitree's "
    "motion service off (robot goes limp) and starts in Passive. <b>Remote:</b> L2 + A = stand up (FixStand), "
    "start = policy, L2 + B = Passive. Left stick up/down = vx (full = 1.0 m/s), left stick left/right = vy (full "
    "clamps at 0.4 m/s), right stick left/right = turn (full = 1.0 rad/s, left = counter-clockwise). Commands are "
    "analog: use the stick fraction below; the log records the exact value. Auto-Passive: tilt > 57 deg or lost state. "
    "In sim the policy reached ~75 % of the commanded speed: slower than commanded is expected.", P))
story.append(Spacer(1, 3 * mm))
rows = [["Stage", "Setup", "Do", "Pass when", "Time"],
        ["1", "Hung in harness, feet free. Controller in Passive.",
         "Move each joint by hand (12): hip, thigh, calf on every leg.",
         "Smooth damped resistance, no jerk, no noise; all joints respond.", "5 min"],
        ["2", "Hung, feet just off the ground.", "L2 + A (stand pose, 2 s), then start; zero command 10 s. "
         "Then L2 + B.", "Legs settle near the stand pose; no shaking or buzzing; no runaway joint.", "2 min"],
        ["3", "On the ground, harness/rope slack but held.", "L2 + A, start; zero command 30 s.",
         "Stands still; no drift beyond ~0.2 m; no oscillation.", "2 min"],
        ["4", "Ground, harness. 3 m marked lane.", "Forward 0.3 m/s (left stick ~30 %) for 3 m. 3 trials.",
         "Walks straight to the 3 m mark, no fall, stops when stick released.", "10 min"],
        ["5", "Ground, harness, clear 4 x 4 m.", "Forward 0.5 m/s (~50 % stick); turn 0.5 rad/s (right stick ~50 %); "
         "sidestep 0.2 m/s (left stick sideways ~20 %). 3 trials each.", "Tracks the command, no fall, no shaking.",
         "20 min"],
        ["6 (opt.)", "Ground, harness, standing on zero command.", "Light push on the side of the body by hand.",
         "Recovers within a few steps, no fall.", "5 min"]]
t = Table(para_rows(rows, style=P, head=ParagraphStyle("hb", parent=P, fontName="Helvetica-Bold")),
          colWidths=[14 * mm, 38 * mm, 58 * mm, 52 * mm, 18 * mm])
t.setStyle(TableStyle(GRID))
story.append(t)
story.append(Spacer(1, 3 * mm))
story.append(Paragraph("Between stages: L2 + B, check motors/temperature by touch, write the trial sheet. "
                       "Film every trial (tripod, side view). After the session: copy logs/*.csv back.", P))
story.append(PageBreak())

# ---------------------------------------------------------------- page 3: trial sheet
story += header("3. Trial sheet")
rows = [["Trial #", "Stage", "Command (vx, vy, wz / stick %)", "Duration", "Success / fall", "Clock time", "Notes"]]
rows += [[str(i), "", "", "", "", "", ""] for i in range(1, 31)]
t = Table(rows, colWidths=[14 * mm, 13 * mm, 44 * mm, 18 * mm, 24 * mm, 18 * mm, 49 * mm], rowHeights=[7 * mm] + [7.2 * mm] * 30)
t.setStyle(TableStyle(GRID + [("FONTSIZE", (0, 0), (-1, -1), 8.5), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
story.append(t)
story.append(Paragraph("Clock time lets the trial be found in the controller log (wall_time column).", S))
story.append(PageBreak())

# ---------------------------------------------------------------- page 4: bring list + command card
story += header("4. Bring list and command card")
items = ["Laptop (ssh to the robot) with dist/go2_robot_bundle_aarch64.tar.gz + .sha256 on it",
         "USB stick with the same bundle (backup)",
         "Ethernet cable + USB-Ethernet adapter",
         "Unitree wireless remote (charged)",
         "Harness or rope for hanging/holding the robot",
         "Phone + tripod for video",
         "Charged robot battery (+ spare if WSO2 has one)",
         "These sheets + pen"]
t = Table([[Paragraph("[  ]", P), Paragraph(x, P)] for x in items], colWidths=[10 * mm, 170 * mm])
t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
story += [t, Spacer(1, 5 * mm), Paragraph("Command card (typed by Daham)", H2)]
cmds = [
    "# laptop: Ethernet to the Go2, laptop IP 192.168.123.51/24",
    "scp go2_robot_bundle_aarch64.tar.gz* unitree@192.168.123.18:~      # Unitree default user/IP, pw 123",
    "ssh unitree@192.168.123.18",
    "uname -m; cat /etc/os-release | head -2        # expect aarch64, Ubuntu 20.04",
    "sha256sum -c go2_robot_bundle_aarch64.tar.gz.sha256",
    "tar -xzf go2_robot_bundle_aarch64.tar.gz && cd go2_robot_bundle_aarch64",
    "./selftest/selftest.sh                          # must print SELFTEST PASS",
    "ip -4 -br addr                                  # interface with 192.168.123.x (usually eth0)",
    "./run_robot.sh eth0                             # robot lying down / hung first",
    "# ... L2+A stand | start policy | L2+B passive | Ctrl+C only in Passive",
    "# laptop, afterwards:",
    "scp unitree@192.168.123.18:~/go2_robot_bundle_aarch64/logs/*.csv robot_logs/YYYYMMDD/",
]
story += [Paragraph(c.replace(" ", "&nbsp;"), MONO) for c in cmds]
story += [Spacer(1, 4 * mm), Paragraph(
    "If the controller prints 'Waiting for connection to robot...' and nothing happens: wrong interface. "
    "'The other process is using the lowcmd channel': expected, it switches Unitree's motion service off. "
    "Normal Unitree mode returns after a robot reboot.", P)]

os.makedirs(os.path.dirname(args.out), exist_ok=True)
doc = SimpleDocTemplate(args.out, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=13 * mm,
                        bottomMargin=12 * mm, title="ePIC fURY WSO2 Go2 test sheets", author="ePIC fURY")
doc.build(story)
print(f"wrote {args.out}")
