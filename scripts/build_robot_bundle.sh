#!/usr/bin/env bash
# Build the Go2 ONBOARD deploy bundle (aarch64) on this x86 workstation. NOTHING here talks to the robot.
#
# The controller runs on the Go2 Edu's own computer (Jetson Orin, aarch64, Ubuntu 20.04 / JetPack 5). To avoid compiling
# (and needing internet/apt) on the robot, this builds inside an emulated arm64 Ubuntu 20.04 container (same glibc 2.31
# as JetPack 5) and packs a self-contained folder:
#   dist/go2_robot_bundle_aarch64/
#     bin/go2_ctrl  bin/go2_golden      controller (with ePIC fURY CSV logging) + golden-test harness, rpath $ORIGIN/../lib
#     lib/                              every non-system shared library they need (onnxruntime, cyclonedds, ...)
#     config/config.yaml                deploy/go2/config/config.yaml (policy_dir: policy)
#     policy/                           deploy/go2/policy (seed 44 model_2999: params/deploy.yaml, exported/policy.onnx, SHA256SUMS)
#     selftest/                         selftest.sh + golden data (no DDS, no motors)
#     run_robot.sh  README_ROBOT.md  BUILD_INFO.txt
#   dist/go2_robot_bundle_aarch64.tar.gz (+ .sha256)
# Then it tests the bundle in a CLEAN arm64 Ubuntu 20.04 container (no -dev packages): libraries resolve, selftest passes.
#
# Needs: docker, arm64 emulation (once per boot: docker run --privileged --rm tonistiigi/binfmt --install arm64),
#        external/unitree_sdk2 (pinned commit, see setup_deploy.sh), external/onnxruntime-linux-aarch64-1.22.0 (SOURCE.txt).
# Usage:  bash scripts/build_robot_bundle.sh               (build + assemble + test + tar)
#         bash scripts/build_robot_bundle.sh --test-only   (re-copy scripts/docs, test + tar an existing build)
#
# Emulation note: onnxruntime 1.22 aborts at start-up under qemu-user on this x86 host (cpuid_info.cc indexes a
# per-core vector by Linux CPU id; qemu shows it the host's SMT topology, 32 CPU ids > core count). The test container
# therefore gets an Orin-like CPU topology (8 cores, no SMT) bind-mounted over /sys/devices/system/cpu and /proc/cpuinfo.
# This is only for emulation; a real Jetson has no SMT and contiguous core ids (see experiments/NOTES.md 2026-12-01).
set -euo pipefail
TEST_ONLY=0
[[ "${1:-}" == "--test-only" ]] && TEST_ONLY=1
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMG=ubuntu:20.04
OUT="$ROOT/dist/go2_robot_bundle_aarch64"
ORT="external/onnxruntime-linux-aarch64-1.22.0"

[[ -f "$ROOT/$ORT/lib/libonnxruntime.so.1.22.0" ]] || { echo "missing $ORT (see its SOURCE.txt)"; exit 1; }
[[ -d "$ROOT/external/unitree_sdk2/lib/aarch64" ]] || { echo "missing external/unitree_sdk2"; exit 1; }
if ! docker run --rm --platform linux/arm64 "$IMG" true 2>/dev/null; then
  echo "arm64 emulation not active -> docker run --privileged --rm tonistiigi/binfmt --install arm64"
  docker run --privileged --rm tonistiigi/binfmt --install arm64 >/dev/null
fi

if [[ $TEST_ONLY == 0 ]]; then
rm -rf "$OUT" "$ROOT/deploy/go2/build-aarch64"
mkdir -p "$OUT"

echo "=== build in arm64 $IMG (emulated, takes a few minutes)"
# apt over https with the host CA bundle + retries: the http mirror intermittently answers 403 from this network
docker run --rm --platform linux/arm64 -v "$ROOT:/work" -v /etc/ssl/certs/ca-certificates.crt:/host-ca.crt:ro -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" "$IMG" bash -euo pipefail -c '
export DEBIAN_FRONTEND=noninteractive
sed -i "s|http://ports.ubuntu.com|https://ports.ubuntu.com|g" /etc/apt/sources.list
printf "Acquire::Retries \"8\";\nAcquire::https::CaInfo \"/host-ca.crt\";\n" > /etc/apt/apt.conf.d/80epic
apt-get update -qq
apt-get install -y -qq --no-install-recommends build-essential python3-pip libyaml-cpp-dev libboost-program-options-dev \
    libeigen3-dev libspdlog-dev libfmt-dev patchelf file ca-certificates >/dev/null
pip3 install -q "cmake==3.31.6"
echo "gcc: $(gcc --version | head -1); cmake: $(cmake --version | head -1)"

# unitree_sdk2 -> /usr/local (inside the container only)
cmake -S /work/external/unitree_sdk2 -B /tmp/sdk2 -DBUILD_EXAMPLES=OFF -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build /tmp/sdk2 -j"$(nproc)" >/dev/null
cmake --install /tmp/sdk2 >/dev/null
ldconfig

B=/work/deploy/go2/build-aarch64
cmake -S /work/deploy/go2 -B $B -DCMAKE_BUILD_TYPE=Release -DORT_DIR=/work/'"$ORT"' -Wno-dev >/dev/null
cmake --build $B -j"$(nproc)" --target go2_ctrl go2_golden 2>&1 | grep -E "error|warning: |Built target" || true

O=/work/dist/go2_robot_bundle_aarch64
mkdir -p $O/bin $O/lib
cp $B/go2_ctrl $B/go2_golden $O/bin/
# bundle every shared library that is not part of a base Ubuntu 20.04 system
for f in $O/bin/*; do
  ldd "$f" | awk "/=> \// {print \$3}" | while read -r lib; do
    case "$(basename "$lib")" in
      libc.so*|libm.so*|libpthread.so*|libdl.so*|librt.so*|libstdc++.so*|libgcc_s.so*|ld-linux*) ;;
      *) cp -Ln "$lib" $O/lib/ ;;
    esac
  done
done
for f in $O/bin/* $O/lib/*; do patchelf --set-rpath "\$ORIGIN/../lib" "$f" 2>/dev/null || true; done
file $O/bin/go2_ctrl
{
  echo "built: $(date -u +%Y-%m-%dT%H:%MZ) in docker arm64 ubuntu:20.04 ($(ldd --version | head -1))"
  echo "compiler: $(gcc --version | head -1)"
  echo "libraries in lib/:"; ls -1 $O/lib | sed "s/^/  /"
} > $O/BUILD_INFO.txt
chown -R "$HOST_UID:$HOST_GID" $O $B
'
fi  # TEST_ONLY
[[ -x "$OUT/bin/go2_ctrl" ]] || { echo "no build in $OUT; run without --test-only"; exit 1; }

echo "=== assemble"
mkdir -p "$OUT/config" "$OUT/policy" "$OUT/selftest" "$OUT/logs"
cp "$ROOT/deploy/go2/config/config.yaml" "$OUT/config/"
cp -r "$ROOT/deploy/go2/policy/params" "$ROOT/deploy/go2/policy/exported" "$ROOT/deploy/go2/policy/SHA256SUMS" "$OUT/policy/"
cp "$ROOT/deploy/go2/selftest/"{selftest.sh,golden_state.csv,golden_expected.csv} "$OUT/selftest/"
cp "$ROOT/deploy/go2/run_robot.sh" "$ROOT/deploy/go2/README_ROBOT.md" "$OUT/"
chmod +x "$OUT/run_robot.sh" "$OUT/selftest/selftest.sh"
{
  echo "repo commit: $(git -C "$ROOT" rev-parse HEAD)$([[ -n "$(git -C "$ROOT" status --porcelain -- deploy scripts)" ]] && echo ' (+ uncommitted changes in deploy/ or scripts/)')"
  echo "unitree_rl_lab: $(git -C "$ROOT/external/unitree_rl_lab" rev-parse --short HEAD), unitree_sdk2: $(git -C "$ROOT/external/unitree_sdk2" rev-parse --short HEAD)"
  echo "onnxruntime: 1.22.0 linux-aarch64 ($ORT/SOURCE.txt)"
  echo "policy: seed 44 model_2999 (experiments/own_flat_seed44_20261127-1505)"
} > "$OUT/BUILD_INFO.repo.txt"

echo "=== test in a CLEAN arm64 $IMG (no -dev packages): libraries + selftest"
EMU="$(mktemp -d)"
for f in possible present online; do echo "0-7" > "$EMU/$f"; done
for i in $(seq 0 7); do
  t="$EMU/cpu$i/topology"; mkdir -p "$t"
  echo "$i" > "$t/core_id"; echo 0 > "$t/physical_package_id"; echo 0 > "$t/cluster_id"; echo "$i" > "$t/thread_siblings_list"
  for x in core_siblings_list package_cpus_list cluster_cpus_list; do echo "0-7" > "$t/$x"; done
  echo 1 > "$EMU/cpu$i/online"
  printf "processor\t: %d\nFeatures\t: fp asimd evtstrm aes pmull sha1 sha2 crc32 atomics fphp asimdhp cpuid asimdrdm lrcpc dcpop asimddp\nCPU implementer\t: 0x41\nCPU architecture: 8\nCPU variant\t: 0x1\nCPU part\t: 0xd42\nCPU revision\t: 1\n\n" "$i" >> "$EMU/cpuinfo"
done
docker rm -f epic_bundle_test >/dev/null 2>&1 || true
docker run -d --name epic_bundle_test --platform linux/arm64 -v "$EMU:/sys/devices/system/cpu:ro" \
  -v "$EMU/cpuinfo:/proc/cpuinfo:ro" -v "$OUT:/b:ro" "$IMG" bash -c '/b/bin/go2_ctrl --version && /b/selftest/selftest.sh' >/dev/null
for _ in $(seq 1 120); do [[ -z "$(docker ps -q -f name=epic_bundle_test)" ]] && break; sleep 5; done  # max 10 min
docker logs epic_bundle_test > "$ROOT/dist/selftest_clean_container.log" 2>&1
docker rm -f epic_bundle_test >/dev/null 2>&1 || true
rm -rf "$EMU"
cat "$ROOT/dist/selftest_clean_container.log"
grep -q "SELFTEST PASS" "$ROOT/dist/selftest_clean_container.log" || { echo "bundle self-test FAILED, no tarball"; exit 1; }

( cd "$ROOT/dist" && tar -czf go2_robot_bundle_aarch64.tar.gz go2_robot_bundle_aarch64 && sha256sum go2_robot_bundle_aarch64.tar.gz > go2_robot_bundle_aarch64.tar.gz.sha256 )
echo
echo "bundle: $ROOT/dist/go2_robot_bundle_aarch64.tar.gz ($(du -h "$ROOT/dist/go2_robot_bundle_aarch64.tar.gz" | cut -f1))"
cat "$ROOT/dist/go2_robot_bundle_aarch64.tar.gz.sha256"
