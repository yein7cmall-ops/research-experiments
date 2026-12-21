#!/bin/bash
set -euo pipefail
r="$PWD"; w=$(mktemp -d /tmp/twinC.XXXXXXXX)
trap 'rm -rf -- "$w"' EXIT
pkg=/mnt/c/temp/spark_200h_2319/iverilog12.deb
printf '%s  %s\n' f19394cee05ad526e0eb3873bc6c17a5828f56df17fbe2db40cb66513a2d4667 "$pkg" | sha256sum -c -
dpkg-deb -x "$pkg" "$w"
lib="$w/usr/lib/x86_64-linux-gnu/ivl"
run(){ "$w/usr/bin/iverilog" -g2012 -B "$lib" -o "$w/test.vvp" "$@"; "$w/usr/bin/vvp" -M "$lib" "$w/test.vvp"; }
run -s uart_tb twin_b.v uart_tb.sv
run -s quick_tb hh_latency.v prob.v learn.v quick_tb.sv
