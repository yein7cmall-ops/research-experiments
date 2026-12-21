#!/bin/bash
set -eu
r=$PWD; w=$(mktemp -d /tmp/cxd.XXXXXXXX)
trap 'rm -rf -- "$w"' EXIT
cd "$w"
pkg=/mnt/c/temp/spark_200h_2319/iverilog12.deb
printf '%s  %s\n' f19394cee05ad526e0eb3873bc6c17a5828f56df17fbe2db40cb66513a2d4667 "$pkg" | sha256sum -c -
dpkg-deb -x "$pkg" .
lib="$w/usr/lib/x86_64-linux-gnu/ivl"
args=(); core=use
if [ "$1" = cells ]; then args+=(-DCELLS); core=cells; fi
./usr/bin/iverilog -g2012 -B "$lib" -s probe -o t.vvp "${args[@]}" "$r/$core.v" "$r/../hh_latency.v" "$r/probe.sv"
cp "$r/$1.in" test.in
./usr/bin/vvp -M "$lib" t.vvp
