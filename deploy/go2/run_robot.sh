#!/usr/bin/env bash
# ePIC fURY: start the deploy controller ON THE GO2 (Daham only, by hand, on site; see README_ROBOT.md).
# Usage:  ./run_robot.sh <interface>      e.g. ./run_robot.sh eth0
# The interface is the one with the 192.168.123.x address (the robot's internal network): check with  ip -4 addr
set -euo pipefail
B="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IFACE="${1:-}"
[[ -n "$IFACE" ]] || { echo "usage: $0 <interface with a 192.168.123.x address>"; ip -4 -br addr; exit 2; }
ip -4 addr show "$IFACE" 2>/dev/null | grep -q "192\.168\.123\." || {
  echo "interface '$IFACE' has no 192.168.123.x address:"; ip -4 -br addr; exit 2; }
[[ -x "$B/bin/go2_ctrl" ]] || { echo "missing $B/bin/go2_ctrl"; exit 1; }

cat <<'EOF'
=====================================================================================
 BEFORE PRESSING ENTER
  - robot LYING DOWN or HANGING in the harness (go2_ctrl switches Unitree's motion
    service off at start -> the robot goes limp if it was standing)
  - remote in hand, area clear, second person ready
 REMOTE
  L2 + A   Passive -> FixStand (stands up over 2 s)
  start    FixStand -> policy (sticks: left = vx / vy, right left-right = turn)
  L2 + B   ANY STATE -> Passive (damping)          <== ABORT
  automatic Passive: tilt > 57 deg (1.0 rad) or lost robot state
 Per-step CSV log goes to logs/ in this folder (copy it back after the session).
=====================================================================================
EOF
read -r -p "Press Enter to start go2_ctrl on $IFACE (Ctrl+C to cancel) "
cd "$B/bin"
exec ./go2_ctrl --network "$IFACE"
