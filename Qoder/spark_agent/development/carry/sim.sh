#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d /tmp/carry.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
pkg=/mnt/c/temp/spark_200h_2319/iverilog12.deb
printf '%s  %s\n' f19394cee05ad526e0eb3873bc6c17a5828f56df17fbe2db40cb66513a2d4667 "$pkg" | sha256sum -c -
dpkg-deb -x "$pkg" .
lib="$work/usr/lib/x86_64-linux-gnu/ivl"
./usr/bin/iverilog -Wall -g2012 -B "$lib" -s tb -o trial.vvp "$root/carry.v" "$root/tb.sv" "$root/../../../Twins/B-Growth/rev2/hh_latency.v"
cp "$1" vectors.in
./usr/bin/vvp -M "$lib" trial.vvp
