#!/usr/bin/env bash
# Build the Go2 sim-to-real stack on a fresh Ubuntu machine (the laptop Daham takes to WSO2).
# NOTHING here talks to the robot. It only installs packages and compiles.
#
# Assumes:
#   - Ubuntu x86-64 (the bundled onnxruntime is linux-x64 only; no ARM, no Windows/WSL).
#     Tested: Ubuntu 26.04 (workstation, gcc 15, cmake 4.2, boost 1.90). Intended also for 22.04 / 24.04
#     (cmake >= 3.18 needed): run it once on the laptop before the visit and check the final "ALL OK".
#   - this repo is cloned (git clone https://github.com/IIT-OSL/ePIC-fURY.git) and you run the script from anywhere in it
#   - internet access and sudo (apt install + installing unitree_sdk2 into /usr/local)
#
# apt packages: build-essential cmake git curl ca-certificates libyaml-cpp-dev libboost-program-options-dev
#               libeigen3-dev libspdlog-dev libfmt-dev   (+ libglfw3-dev for MuJoCo)
#   (unitree's README says libboost-all-dev; only program_options is used, and -all pulls ~180 packages incl. gcc/MPI)
#
# What it does (each step is skipped if already done):
#   1. apt packages
#   2. clone, at the pinned commits, into external/:  unitree_rl_lab, unitree_sdk2, unitree_mujoco
#   3. build unitree_sdk2 and install it to /usr/local (+ ldconfig)
#   4. build go2_ctrl from deploy/go2/CMakeLists.txt  -> deploy/go2/build/go2_ctrl
#      (reads deploy/go2/config/config.yaml, policy in deploy/go2/policy = seed 44, model_2999)
#   5. (unless --no-mujoco) MuJoCo 3.3.6 + unitree_mujoco -> external/unitree_mujoco/simulate/build/unitree_mujoco
#   6. checks: policy checksums, binary links, --version
#
# Usage:  bash scripts/setup_deploy.sh [--no-mujoco]
set -euo pipefail

WITH_MUJOCO=1
[[ "${1:-}" == "--no-mujoco" ]] && WITH_MUJOCO=0

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXT="$ROOT/external"
JOBS="$(nproc)"

URL_LAB_REPO=https://github.com/unitreerobotics/unitree_rl_lab.git
URL_LAB_COMMIT=4960b84732b0c2ec593dccbfe963fda1bcd7b1e3
SDK2_REPO=https://github.com/unitreerobotics/unitree_sdk2.git
SDK2_COMMIT=b7fec6020eb93d4c059a6edf19905e12a75a8d3d
MJ_REPO=https://github.com/unitreerobotics/unitree_mujoco.git
MJ_COMMIT=1eb6642e3f3fdfb7fb13a9794fd6a2dd93ea0e7d
MUJOCO_VER=3.3.6
MUJOCO_SHA256=049204172901afad251070385a6badf46d795ebe47403d093f8469557eeeab5a

step() { echo; echo "=== $* ==="; }

# ---------------------------------------------------------------- checks
[[ "$(uname -m)" == "x86_64" ]] || { echo "ERROR: needs x86-64 (bundled onnxruntime is linux-x64)"; exit 1; }
. /etc/os-release
echo "OS: $PRETTY_NAME   repo: $ROOT"

# ---------------------------------------------------------------- 1. apt
step "1. apt packages"
PKGS="build-essential cmake git curl ca-certificates libyaml-cpp-dev libboost-program-options-dev libeigen3-dev libspdlog-dev libfmt-dev"
[[ $WITH_MUJOCO == 1 ]] && PKGS="$PKGS libglfw3-dev"
missing=$(for p in $PKGS; do dpkg -s "$p" >/dev/null 2>&1 || echo "$p"; done)
if [[ -n "$missing" ]]; then
  sudo apt-get update
  # the local mirror sometimes returns 403 on single files; retry with --fix-missing
  sudo apt-get install -y $missing || sudo apt-get install -y --fix-missing $missing
else
  echo "all installed"
fi
cmake_ver=$(cmake --version | head -1 | awk '{print $3}')
echo "cmake $cmake_ver, $(g++ --version | head -1)"

# ---------------------------------------------------------------- 2. clones
step "2. clones at pinned commits"
mkdir -p "$EXT"
clone() {  # dir repo commit
  local d="$EXT/$1"
  if [[ ! -d "$d/.git" ]]; then git clone "$2" "$d"; fi
  if [[ "$(git -C "$d" rev-parse HEAD)" != "$3" ]]; then
    git -C "$d" fetch origin
    git -C "$d" checkout --detach "$3"
  fi
  echo "$1 @ $(git -C "$d" rev-parse --short HEAD)"
}
clone unitree_rl_lab "$URL_LAB_REPO" "$URL_LAB_COMMIT"
clone unitree_sdk2   "$SDK2_REPO"    "$SDK2_COMMIT"
[[ $WITH_MUJOCO == 1 ]] && clone unitree_mujoco "$MJ_REPO" "$MJ_COMMIT"

# ---------------------------------------------------------------- 3. unitree_sdk2
step "3. unitree_sdk2 -> /usr/local"
if [[ -f /usr/local/lib/libunitree_sdk2.a && -d /usr/local/include/ddscxx ]]; then
  echo "already installed in /usr/local"
else
  cmake -S "$EXT/unitree_sdk2" -B "$EXT/unitree_sdk2/build" -DBUILD_EXAMPLES=OFF -DCMAKE_BUILD_TYPE=Release
  cmake --build "$EXT/unitree_sdk2/build" -j"$JOBS"
  sudo cmake --install "$EXT/unitree_sdk2/build"
fi
sudo ldconfig

# ---------------------------------------------------------------- 4. go2_ctrl
step "4. go2_ctrl (deploy/go2)"
cmake -S "$ROOT/deploy/go2" -B "$ROOT/deploy/go2/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$ROOT/deploy/go2/build" -j"$JOBS"

# ---------------------------------------------------------------- 5. MuJoCo
if [[ $WITH_MUJOCO == 1 ]]; then
  step "5. MuJoCo $MUJOCO_VER + unitree_mujoco"
  if [[ ! -d "$EXT/mujoco-$MUJOCO_VER" ]]; then
    tgz="$(mktemp -d)/mujoco.tgz"
    curl -fL -o "$tgz" "https://github.com/google-deepmind/mujoco/releases/download/$MUJOCO_VER/mujoco-$MUJOCO_VER-linux-x86_64.tar.gz"
    echo "$MUJOCO_SHA256  $tgz" | sha256sum -c -
    tar -xzf "$tgz" -C "$EXT"
  fi
  ln -sfn "../../mujoco-$MUJOCO_VER" "$EXT/unitree_mujoco/simulate/mujoco"   # as in unitree_mujoco's README
  # -include cstdint: jstest.cc misses #include <cstdint> (fails on gcc >= 13); avoids editing upstream
  cmake -S "$EXT/unitree_mujoco/simulate" -B "$EXT/unitree_mujoco/simulate/build" \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS="-include cstdint"
  cmake --build "$EXT/unitree_mujoco/simulate/build" -j"$JOBS"
else
  step "5. MuJoCo skipped (--no-mujoco)"
fi

# ---------------------------------------------------------------- 6. checks
step "6. checks"
( cd "$ROOT/deploy/go2/policy" && sha256sum -c SHA256SUMS )
BIN="$ROOT/deploy/go2/build/go2_ctrl"
if ldd "$BIN" | grep -q "not found"; then ldd "$BIN" | grep "not found"; echo "ERROR: missing libraries"; exit 1; fi
"$BIN" --version
[[ $WITH_MUJOCO == 1 ]] && test -x "$EXT/unitree_mujoco/simulate/build/unitree_mujoco"

cat <<EOF

ALL OK
  controller : $BIN
  config     : $ROOT/deploy/go2/config/config.yaml
  policy     : $ROOT/deploy/go2/policy  (seed 44, model_2999)
$( [[ $WITH_MUJOCO == 1 ]] && echo "  simulator  : $EXT/unitree_mujoco/simulate/build/unitree_mujoco" )

Sim-to-sim (loopback, no robot):
  cd $EXT/unitree_mujoco/simulate/build && ./unitree_mujoco -r go2 -s scene.xml -i 0 -n lo
  cd $ROOT/deploy/go2/build && ./go2_ctrl --network lo
Real robot: Daham only, on site, see experiments/deploy_notes.md.
EOF
