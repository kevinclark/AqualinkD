#!/usr/bin/env python3
"""Assert each case's expected Alive behaviour; print what was judged. Exit 1 on any failure or missing case.
Times are seconds from AqualinkD's start; messages after AqualinkD is stopped (its last will) are left out."""
import pathlib, sys
OUT = pathlib.Path(sys.argv[1])
fails, judged = [], 0

def load(name):
    d = OUT / name
    if not (d / "mqtt.txt").exists() or not (d / "end.txt").exists():
        fails.append(f"{name}: no output (case did not run)"); return None
    t0 = float(open(d / "start.txt").read().split()[0])
    t_end = float(open(d / "end.txt").read().split()[0]) - t0
    msgs = []
    for line in open(d / "mqtt.txt"):
        ts, topic, payload = line.split(maxsplit=2)
        t = float(ts) - t0
        if -0.05 <= t < t_end:                         # skip the seeded retained values and the last will
            msgs.append((t, topic.split("/")[-1], payload.strip()))
    status = [float(l.split()[0]) - t0 for l in open(d / "panel.txt") if "now sending status" in l]
    received = []                                      # what the broker got from AqualinkD, in order
    if (d / "mosq.log").exists():
        for line in open(d / "mosq.log", errors="replace"):
            if "Received PUBLISH from aqualinkd" in line and "'aqualinkd/" in line:
                topic = line.split("'")[1].split("/")[-1]
                if topic in ("Alive", "Filter_Pump"):
                    received.append(topic)
    return dict(msgs=msgs, status=status, received=received, log=open(d / "aqualinkd.log", errors="replace").read())

def alive(c): return [(t, p) for t, k, p in c["msgs"] if k == "Alive"]
def pump(c):  return [(t, p) for t, k, p in c["msgs"] if k == "Filter_Pump"]
def r2(xs):   return [(round(t, 2), p) for t, p in xs]

def expect(name, cond, what):
    global judged
    judged += 1
    print(f"{'PASS' if cond else 'FAIL'}  {name}: {what}")
    if not cond: fails.append(f"{name}: {what}")

for name in ("master", "branch-off"):
    c = load(name)
    if c is None: continue
    a = alive(c)
    expect(name, a and a[0][1] == "1" and a[0][0] < c["status"][0], f"Alive 1 at connect, before the first status at {c['status'][0]:.2f} ({r2(a)})")
    expect(name, all(p == "1" for _, p in a), f"Alive never 0 while running ({r2(a)})")
    # Which of the two reaches the broker first is a race (first broadcast vs the MQTT connection opening).
    pu = pump(c); on = [t for t, p in pu if p == "1"]
    expect(name, sorted(c["received"][:2]) == ["Alive", "Filter_Pump"] and on and on[0] >= c["status"][0],
           f"broker log: Alive 1 and the Filter_Pump default both sent before the first status ({c['received'][:4]}, pump 1 at {on[0] if on else None})")

for name, late in (("branch-on", False), ("branch-on-late", True), ("branch-on-chk0", False), ("branch-on-broker-late", False)):
    c = load(name)
    if c is None: continue
    a, pu, st = alive(c), pump(c), c["status"][0]
    ones = [t for t, p in a if p == "1"]
    expect(name, a and a[0][1] == "0", f"first Alive is 0 ({r2(a)})")
    expect(name, ones and st <= ones[0] < st + 1.0 and all(p == "0" for t, p in a if t < st),
           f"Alive 0 until the first status at {st:.2f}, 1 within 1 s of it ({r2(a)})")
    pump_on = [t for t, p in pu if p == "1"]
    expect(name, pump_on and ones and pump_on[0] <= ones[0], f"Filter_Pump 1 no later than Alive 1 (pump {r2([(x,'') for x in pump_on[:1]])}, alive {ones[:1]})")
    r = c["received"]
    expect(name, "Alive" in r and "Filter_Pump" in r and r.index("Alive") < r.index("Filter_Pump"),
           f"broker log: Alive 0 reaches the broker before any Filter_Pump ({r[:4]})")

c = load("branch-on-broker-late")
if c is not None:
    bstart = [float(l.split()[0]) for l in open(OUT / "branch-on-broker-late" / "broker.txt") if "started" in l]
    t0 = float(open(OUT / "branch-on-broker-late" / "start.txt").read().split()[0])
    bs = bstart[0] - t0 if bstart else 99
    early0 = [t for t, p in alive(c) if p == "0" and bs < t < c["status"][0]]
    expect("branch-on-broker-late", bool(early0), f"reconnected after the failed first connect and before the first status, Alive 0 then ({r2(alive(c))}, broker up {bs:.2f})")

# A first status whose checksum is 0x00 (the AllButton duplicate filter's initial value) is still applied:
# the probes before it have already set last_checksum.
c = load("master-chk0")
if c is not None:
    pu = [t for t, p in pump(c) if p == "1"]; st = c["status"][0]
    expect("master-chk0", pu and st <= pu[0] < st + 1.0, f"0x00-checksum first status applied at once (pump 1 at {pu[:1]}, status {st:.2f})")

c = load("branch-on-pda")
if c is not None:
    a = alive(c)
    expect("branch-on-pda", a and a[0][1] == "1" and all(p == "1" for _, p in a), f"PDA: Alive 1 at connect, never 0 ({r2(a)})")
    expect("branch-on-pda", "not supported in PDA mode" in c["log"], "PDA: warning logged")
    expect("branch-on-pda", "Didn't understand panel type" not in c["log"], "PDA: panel type accepted")

c = load("branch-on-reconnect")
if c is not None:
    a = alive(c)
    before = [(t, p) for t, p in a if t < 14.0]
    after = [(t, p) for t, p in a if t > 14.0]
    expect("branch-on-reconnect", before and before[-1][1] == "1", f"Alive 1 before the broker restart ({r2(before)})")
    expect("branch-on-reconnect", after and all(p == "1" for _, p in after), f"after the broker restart Alive is 1 on reconnect, no 0 ({r2(after)})")

print(f"judged {judged} checks, {len(fails)} failed")
if judged == 0 or fails:
    print("\n".join(fails)); sys.exit(1)
