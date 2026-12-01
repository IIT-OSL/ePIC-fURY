#!/usr/bin/env bash
# ePIC fURY robot bundle self-test. SAFE: does not use DDS, the network or the motors. Run it on the Go2's computer
# before the first go2_ctrl start:   ./selftest.sh
# Checks: CPU/OS, every shared library resolves, policy files match SHA256SUMS, and the golden test: the controller's
# own observation + ONNX + action code (bin/go2_golden) on 200 states recorded in Isaac Lab must reproduce Isaac Lab's
# policy input, action and joint target to within 1e-4.
set -uo pipefail
B="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # bundle root (this script is in selftest/)
ok=1
echo "== machine: $(uname -m), $(. /etc/os-release; echo "$PRETTY_NAME"), glibc $(ldd --version | head -1 | awk '{print $NF}')"
[[ "$(uname -m)" == "aarch64" ]] || { echo "FAIL: this bundle is for aarch64 (Go2 Jetson)"; ok=0; }

echo "== shared libraries"
for b in go2_ctrl go2_golden; do
  if [[ ! -x "$B/bin/$b" ]]; then echo "FAIL: $B/bin/$b missing"; ok=0
  elif ldd "$B/bin/$b" | grep -q "not found"; then ldd "$B/bin/$b" | grep "not found"; echo "FAIL: $b has missing libraries"; ok=0
  else echo "ok: $b"; fi
done

echo "== policy files"
( cd "$B/policy" && sha256sum -c SHA256SUMS ) || ok=0

echo "== golden test (controller code path vs Isaac Lab, 200 steps)"
out="$(mktemp)"
if "$B/bin/go2_golden" "$B/policy" "$B/selftest/golden_state.csv" "$out"; then
  awk -F, 'NR==FNR { for (i=1;i<=NF;i++) e[FNR,i]=$i; n=NF; next }
           { for (i=1;i<=NF;i++) { d=$i-e[FNR,i]; if (d<0) d=-d; if (d>m) m=d } rows++ }
           END { printf "rows %d, columns %d, max |diff| %.3g\n", rows, n, m; exit (m <= 1e-4 && rows == 200) ? 0 : 1 }' \
      "$B/selftest/golden_expected.csv" "$out" && echo "ok: golden test" || { echo "FAIL: golden test"; ok=0; }
else
  echo "FAIL: go2_golden did not run"; ok=0
fi
rm -f "$out"

echo "== timing: 200 golden steps on this CPU (observation + ONNX inference + action, incl. process start)"
t0=$(date +%s%N); "$B/bin/go2_golden" "$B/policy" "$B/selftest/golden_state.csv" /dev/null >/dev/null; t1=$(date +%s%N)
echo "$(( (t1 - t0) / 1000000 )) ms total (the robot has 20 ms per step; inference alone is far below 1 ms on x86)"

if [[ $ok == 1 ]]; then echo; echo "SELFTEST PASS"; exit 0; else echo; echo "SELFTEST FAIL - do not run go2_ctrl"; exit 1; fi
