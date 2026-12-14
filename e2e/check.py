#!/usr/bin/env python3
"""Assert each case's expected Alive behaviour; print what was judged. Exit 1 on any failure or missing case."""
import pathlib, sys
OUT = pathlib.Path(sys.argv[1])
fails, judged = [], 0

def load(name):
    d = OUT / name
    if not (d / "mqtt.txt").exists():
        fails.append(f"{name}: no output (case did not run)"); return None, None
    t0 = float(open(d / "start.txt").read().split()[0])
    msgs = []
    for line in open(d / "mqtt.txt"):
        ts, topic, payload = line.split(maxsplit=2)
        if float(ts) >= t0 - 0.05:                     # skip the seeded retained values read at subscribe time
            msgs.append((float(ts) - t0, topic.split("/")[-1], payload.strip()))
    return msgs, open(d / "aqualinkd.log", errors="replace").read()

def alive(msgs): return [(t, p) for t, k, p in msgs if k == "Alive"]
def pump(msgs):  return [(t, p) for t, k, p in msgs if k == "Filter_Pump"]

def expect(name, cond, what):
    global judged
    judged += 1
    print(f"{'PASS' if cond else 'FAIL'}  {name}: {what}")
    if not cond: fails.append(f"{name}: {what}")

STATUS_AT = 8.0
for name in ("master", "branch-off"):
    m, log = load(name)
    if m is None: continue
    a = alive(m)
    expect(name, a and a[0][1] == "1" and a[0][0] < STATUS_AT, f"first Alive is 1, before the first status ({a[:2]})")
    expect(name, all(p == "1" for _, p in a), f"Alive never 0 ({a})")

m, log = load("branch-on")
if m is not None:
    a, pu = alive(m), pump(m)
    expect("branch-on", a and a[0][1] == "0" and a[0][0] < STATUS_AT, f"first Alive is 0, before the first status ({a[:1]})")
    ones = [t for t, p in a if p == "1"]
    expect("branch-on", ones and ones[0] >= STATUS_AT, f"Alive 1 only after the first status at {STATUS_AT}s ({ones[:1]})")
    pump_on = [t for t, p in pu if p == "1"]
    expect("branch-on", pump_on and ones and pump_on[0] <= ones[0], f"Filter_Pump 1 published no later than Alive 1 (pump {pump_on[:1]}, alive {ones[:1]})")
    order = [(k, p) for _, k, p in m]                  # file order = broker delivery order
    first0 = order.index(("Alive", "0")) if ("Alive", "0") in order else 99
    firstpump = next((i for i, (k, _) in enumerate(order) if k == "Filter_Pump"), 99)
    expect("branch-on", first0 < firstpump, f"first Alive 0 delivered before any Filter_Pump state ({order[:4]})")

m, log = load("branch-on-late")
if m is not None:
    a = alive(m); ones = [t for t, p in a if p == "1"]
    expect("branch-on-late", a and a[0][1] == "0" and ones and ones[0] >= 25.0, f"Alive 0 until the first status at 25 s ({a})")

# A first status whose checksum is 0x00 (the AllButton duplicate filter's initial value) is still applied:
# the probes before it have already set last_checksum.
for name in ("master-chk0", "branch-on-chk0"):
    m, log = load(name)
    if m is None: continue
    pu = pump(m); pump_on = [t for t, p in pu if p == "1"]
    expect(name, pump_on and STATUS_AT <= pump_on[0] < STATUS_AT + 1, f"0x00-checksum first status applied at once ({pu})")
    if name == "branch-on-chk0":
        a = alive(m); ones = [t for t, p in a if p == "1"]
        expect(name, ones and STATUS_AT <= ones[0] < STATUS_AT + 1, f"Alive 1 with it ({a})")

m, log = load("branch-on-pda")
if m is not None:
    a = alive(m)
    expect("branch-on-pda", a and a[0][1] == "1" and all(p == "1" for _, p in a), f"PDA: Alive 1 at connect, never 0 ({a})")
    expect("branch-on-pda", "not supported in PDA mode" in log, "PDA: warning logged")

m, log = load("branch-on-reconnect")
if m is not None:
    a = alive(m)
    after = [(t, p) for t, p in a if t > 14.0]
    expect("branch-on-reconnect", after and after[0][1] == "1" and all(p == "1" for _, p in after),
           f"after the broker restart Alive is 1 at reconnect, no 0 ({after})")

def received(name):
    """Topics the broker received from AqualinkD, in order, from mosquitto's own log."""
    out = []
    for line in open(OUT / name / "mosq.log", errors="replace"):
        if "Received PUBLISH from aqualinkd" in line and "'aqualinkd/" in line:
            topic = line.split("'")[1].split("/")[-1]
            if topic in ("Alive", "Filter_Pump"):
                out.append(topic)
    return out

m, log = load("branch-on-broker-late")
if m is not None:
    r = received("branch-on-broker-late")
    first_alive = r.index("Alive") if "Alive" in r else 99
    first_pump = r.index("Filter_Pump") if "Filter_Pump" in r else 99
    expect("branch-on-broker-late", first_alive < first_pump, f"broker down at start: AqualinkD's first Alive reaches the broker before any Filter_Pump ({r[:5]})")
    a = [(t, p) for t, k, p in m if k == "Alive"]
    ones = [t for t, p in a if p == "1" and t > 1]
    expect("branch-on-broker-late", ones and ones[0] >= STATUS_AT, f"Alive 1 only after the first status ({a})")
    expect("branch-on-broker-late", "Alive" in r and "Filter_Pump" in r, f"judged real traffic ({len(r)} publishes)")

m, log = load("branch-on")
if m is not None:
    r = received("branch-on")
    expect("branch-on", r and r[0] == "Alive", f"broker log: first publish received is Alive ({r[:4]})")

m, log = load("master")
if m is not None:
    r = received("master")
    expect("master", r and r[0] == "Filter_Pump", f"broker log, stock: a Filter_Pump default reaches the broker before Alive ({r[:4]})")

print(f"judged {judged} checks, {len(fails)} failed")
if judged == 0 or fails:
    print("\n".join(fails)); sys.exit(1)
