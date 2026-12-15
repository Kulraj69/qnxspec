#!/bin/sh
# Run only when SDP 8.0 is installed and its environment is sourced.
# Appends the evidence to TARGET_PROOF.md. Refuses to write a claim it did not observe.
set -eu
out=${1:-../TARGET_PROOF.md}
qcc_bin=${QNX_HOST:-}/usr/bin/qcc
if [ ! -x "$qcc_bin" ] && ! command -v qcc >/dev/null 2>&1; then
  echo "qcc not found: source the SDP environment first (e.g. . ~/qnx800/qnxsdp-env.sh)" >&2
  exit 2
fi
tmp=$(mktemp -d)
cp ../samples/hello.c "$tmp/"
( cd "$tmp" && qcc -Vgcc_ntoaarch64le -o hello hello.c )
file "$tmp/hello" | tee "$tmp/file.txt"
if ! grep -q 'aarch64' "$tmp/file.txt"; then
  echo "refusing: the produced binary is not an aarch64 ELF" >&2
  exit 3
fi
if command -v mkifs >/dev/null 2>&1; then
  mkifs -v ../build/buildfile "$tmp/image.ifs" && file "$tmp/image.ifs"
else
  echo "mkifs not found: build file not exercised" >&2
fi
{
  echo
  echo "## Observed $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo '```'
  cat "$tmp/file.txt"
  echo '```'
} >> "$out"
echo "appended evidence to $out"
