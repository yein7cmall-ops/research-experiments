#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
root="$PWD"
work=$(mktemp -d /tmp/BLAB-C.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
pkg=/mnt/c/temp/spark_200h_2319/iverilog12.deb
printf '%s  %s\n' f19394cee05ad526e0eb3873bc6c17a5828f56df17fbe2db40cb66513a2d4667 "$pkg" | sha256sum -c -
dpkg-deb -x "$pkg" .
lib="$work/usr/lib/x86_64-linux-gnu/ivl"
./usr/bin/iverilog -g2012 -B "$lib" -s tb -o test.vvp "$root"/rtl/{hh_latency,trace_uart,relation}.v "$root"/counterproof/{lab,counter}.v "$root/checks/tb.sv"
for stage in first second; do
 mkdir "$work/$stage"
 cd "$work/$stage"
 python3 -B -S "$root/contrast/check.py" prepare "$stage"
 ./../usr/bin/vvp -M "$lib" ../test.vvp > wire.log
 python3 -B -S "$root/contrast/check.py" capture "$stage"
done
python3 -B -S "$root/contrast/check.py" score
