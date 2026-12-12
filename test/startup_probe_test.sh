#!/bin/sh
# Host test for source/startup_probe.h (no serial I/O). Run from anywhere.
set -e
d=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
cc -Wall -I"$d/../source" -o "$out/startup_probe_test" "$d/startup_probe_test.c"
"$out/startup_probe_test"
