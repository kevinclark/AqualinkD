#!/usr/bin/env python3
"""Print one case's timeline in seconds from AqualinkD's start: panel phases, Alive/Filter_Pump messages, log lines."""
import re, sys, pathlib
d = pathlib.Path(sys.argv[1])
t0 = float(open(d / "start.txt").read().split()[0])
ev = []
for line in open(d / "mqtt.txt"):
    ts, topic, payload = line.split(maxsplit=2)
    ev.append((float(ts) - t0, f"mqtt {topic} = {payload.strip()}"))
for line in list(open(d / "panel.txt")) + list(open(d / "broker.txt")):
    ts, rest = line.split(maxsplit=1)
    ev.append((float(ts) - t0, rest.strip()))
print(f"== {d.name}")
for t, e in sorted(ev):
    print(f"{t:8.2f}  {e}")
keys = ("Alive", "Got probe", "Starting communication", "PDA mode", "MQTT", "Error", "ERROR")
print("-- aqualinkd log (selected)")
for line in open(d / "aqualinkd.log", errors="replace"):
    if any(k in line for k in keys):
        print("   " + line.rstrip()[:200])
