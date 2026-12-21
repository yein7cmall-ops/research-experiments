#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
root="$PWD"
work=$(mktemp -d /tmp/b-replay.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
pkg=/mnt/c/temp/spark_200h_2319/iverilog12.deb
printf '%s  %s\n' f19394cee05ad526e0eb3873bc6c17a5828f56df17fbe2db40cb66513a2d4667 "$pkg" | sha256sum -c -
dpkg-deb -x "$pkg" .
lib="$work/usr/lib/x86_64-linux-gnu/ivl"
python3 -B -S "$root/replay/run.py" prepare
./usr/bin/iverilog -g2012 -B "$lib" -s tb -o test.vvp "$root"/rtl/*.v "$root/checks/tb.sv"
./usr/bin/vvp -M "$lib" test.vvp > wire.log
python3 -B -S "$root/replay/run.py" capture
python3 -B -S "$root/replay/run.py" score
