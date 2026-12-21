#!/bin/bash
set -eu
r=$PWD
w=$(mktemp -d /tmp/cx.XXXXXXXX)
trap 'rm -rf -- "$w"' EXIT
cd "$w"
pkg=/mnt/c/temp/spark_200h_2319/iverilog12.deb
printf '%s  %s\n' f19394cee05ad526e0eb3873bc6c17a5828f56df17fbe2db40cb66513a2d4667 "$pkg" | sha256sum -c -
dpkg-deb -x "$pkg" .
lib="$w/usr/lib/x86_64-linux-gnu/ivl"
if [ "$1" = uart ]; then
 ./usr/bin/iverilog -g2012 -B "$lib" -s uart_tb -o test.vvp "$r/twin_b.v" "$r/uart_tb.sv"
else
 ./usr/bin/iverilog -g2012 -B "$lib" -s core_tb -o test.vvp "$r/learn.v" "$r/hh_latency.v" "$r/prob.v" "$r/core_tb.sv"
 cp "$r/vectors.txt" in.txt
fi
./usr/bin/vvp -M "$lib" test.vvp
