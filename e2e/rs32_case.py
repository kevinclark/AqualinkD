#!/usr/bin/env python3
"""RS-32 end-to-end case: AqualinkD against a fake panel with an RS Serial Adapter slot and power centers B and D (no C).
usage: rs32_case.py <name> <binary> <web> <single|stacked|touch|basic> <seed> [iaqtouch_status_secs]
basic: only the AllButton ID and the same pump, no light commands. NOCMD=1 skips them in touch too.
touch: single, with an AqualinkTouch at 0x30 whose page loads each stop the adapter polls for 2.2 s, and a pump that is switched
off and on and then primes (as measured on a real RS-16 on 2026-12-24).
single: one on or off every 3 s. stacked: on->off and off->on, 0.1-0.5 s apart. The adapter is polled every 0.25 s; the
reply to a set (type 2) has the new state in byte 5 and 0 in byte 6, to a query (type 3) the state in byte 6, as read from a real
RS-16 on 2026-11-15; the relay moves within 0.1 s."""
import os, random, re, select, subprocess, sys, threading, time, tty
name, binary, web, mode = sys.argv[1:5]; status_secs = sys.argv[6] if len(sys.argv) > 6 else "0"
D = f"{os.getcwd()}/out/{name}"; os.makedirs(D, exist_ok=True)
random.seed(int(sys.argv[5])); has_pump = mode in ("touch", "basic"); nocmd = mode == "basic" or bool(os.environ.get("NOCMD"))
def frame(dest, cmd, data=b""):
    raw = bytes([dest, cmd]) + bytes(data); raw += bytes([(0x12 + sum(raw)) & 0xFF])
    return b"\x10\x02" + raw.replace(b"\x10", b"\x10\x00") + b"\x10\x03"
master, slave = os.openpty(); tty.setraw(master); tty.setraw(slave)
relays = {}                    # adapter id -> bool, 0x20-0x23 = B5-B8, 0x2c-0x33 = D1-D8
relays.update({i: False for i in list(range(0x1c, 0x24)) + list(range(0x2c, 0x34))})
moves, sets, keys, t0, stop, normal_at = [], [], [], time.time(), False, 6.0
def ask(f, wait=0.04):
    while select.select([master], [], [], 0)[0]: os.read(master, 4096)
    os.write(master, f); buf = b""; end = time.time() + wait
    while time.time() < end:
        if select.select([master], [], [], 0.005)[0]: buf += os.read(master, 4096)
        m = re.search(rb"\x10\x02\x00\x01(.)(.).\x10\x03", buf.replace(b"\x10\x00", b"\x10"), re.S)
        if m: return m[1][0], m[2][0]
def bank(base):                # LED n (1-based), two bits each; relay r = LED r+3; byte 0 starts at 0x01
    v = [1, 0, 0, 0, 0]
    for r in range(1, 9):
        if relays.get(base + r - 1): n = r + 2; v[n // 4] |= 1 << (2 * (n % 4))
    return bytes(v)
PAGES = {0x01: 0x01, 0x18: 0x36, 0x06: 0x5b}   # key pressed -> page
reads, pump_at, screen = [], time.time() + 1e9, 0x01
def pump():                    # LED on?, speed it replies with (None = no reply), what the status page says
    s = time.time() - pump_at  # off at 0, on at 30, priming until 90, dead from 150 to 190
    if s < 0 or 90 <= s < 150 or s >= 190: return True, 2750, "RPM: 2750"
    if s < 30: return False, 2750 if s < 1 else None, None
    if s < 31.2: return True, None, None   # like the real one, it needs a second to wake up; the panel asks every 0.35 s
    if s < 90: return True, 2500, "*** Priming ***" if s >= 41 else None
    return True, None, "(Offline)"
def ask_pump(cmd, value):
    rpm = pump()[1]
    os.write(master, frame(0x78, cmd, bytes([0]) + ((rpm or 0) * 4).to_bytes(2, "little")))
    if rpm: os.write(master, frame(0, 0x1f, bytes([cmd]) + value(rpm)))
def load(page):
    global screen
    screen = page; ask(frame(0x30, 0x23, bytes([page, 0])))
    if page == 0x5b:
        reads.append(time.time()); line = pump()[2]
        if line:
            for n, t in enumerate(("Jandy ePUMP   1", line.center(16) if line[0] in "*(" else "    " + line)): ask(frame(0x30, 0x25, bytes([n]) + t.encode() + b"\0"))
    ask(frame(0x30, 0x28, b"\0")); time.sleep(2.1)
def panel():
    pending, nx = None, dict(p=0, s=0, a=0, l=0, r=0, t=0, e=0)
    while not stop:
        now = time.time() - t0
        if now < normal_at:
            if now >= nx['p']:
                for d in (0x08, 0x48) + ((0x30,) if mode == "touch" else ()): ask(frame(d, 0))
                nx['p'] = now + 0.1
            time.sleep(0.01); continue
        if pending and now >= pending[0]:
            _, i, v = pending; pending = None
            if relays[i] != v: relays[i] = v; moves.append((time.time(), i, v))
        if now >= nx['s']:
            k = ask(frame(0x08, 2, bytes([0, 0x10 * pump()[0], 0, 0, 0]))); nx['s'] = now + 0.5
            if k and k[1]: keys.append((time.time(), k[1]))
        if now >= nx['l']:
            ask(frame(0x08, 8))
            for t in ("AIR TEMP 60`F", "12/24/26 THU", "10:15 AM"): ask(frame(0x08, 3, b"\0" + t.ljust(16).encode()))
            nx['l'] = now + 4
        if now >= nx['r']:
            for d, b in ((0x28, 0x1c), (0x2a, 0x2c)): os.write(master, frame(d, 2, bank(b))); os.write(master, frame(0, 1, b"\0\0"))
            nx['r'] = now + 0.35
        if has_pump and pump()[0] and now >= nx['e']:   # the real panel doesn't ask a pump that's off (2026-12-24)
            ask_pump(0x44, lambda v: bytes([0]) + (v * 4).to_bytes(2, "little") + b"\0")
            ask_pump(0x45, lambda v: bytes([0, 5]) + (v // 4).to_bytes(2, "little")); nx['e'] = now + (0.35 if 28 < now - pump_at < 31.2 else 11)
        if mode == "touch" and now >= nx['t']:
            if not nx['t']: load(0x01)
            k = ask(frame(0x30, 0x30)); nx['t'] = now + 0.4
            if k and k[1] in PAGES: load(PAGES[k[1]])
        if now >= nx['a']:
            r = ask(frame(0x48, 2, bytes([0, 0x10 * pump()[0], 0, 0, 0]))); nx['a'] = now + 0.25
            if r and 0x15 <= r[1] <= 0x33:
                st, i = r; old = relays.get(i, False)
                if st in (0x80, 0x81):
                    sets.append((time.time(), i, st == 0x81))
                    if i in relays: pending = (now + 0.1, i, st == 0x81)
                os.write(master, frame(0x48, 0x13, bytes([2, int(st == 0x81), 0, i] if st else [3, 0, int(old), i])))
        time.sleep(0.005)
open(f"{D}/m.conf", "w").write("user root\nlistener 1883 127.0.0.1\nallow_anonymous true\n")
subprocess.run(["mosquitto", "-c", f"{D}/m.conf", "-d"]); time.sleep(.5)
sub = subprocess.Popen(["mosquitto_sub", "-h", "127.0.0.1", "-v", "-F", "%U %t %p", "-t", "aqualinkd/#", "-t", "homeassistant/#"], stdout=open(f"{D}/mqtt.txt", "w"))
labels = [f"button_{n:02d}_label={l}" for n, l in [(1, "Filter Pump"), (2, "Spa"), (16, "Aux B7"), (17, "Aux B8")]
          + [(n, "NONE") for n in range(18, 26)] + [(26 + k, f"Light {k+1}") for k in range(6)] + [(32, "NONE"), (33, "NONE")]
          + [(34, "Pool Heater"), (35, "Spa Heater"), (36, "Extra Aux")]]
open(f"{D}/a.conf", "w").write("\n".join(["listen_address=http://127.0.0.1:8080", f"serial_port={os.ttyname(slave)}", "log_level=NOTICE",
    f"web_directory={web}", "panel_type=RS-32 Combo (Pool & Spa)", "device_id=0x08", *([] if mode == "basic" else ["rssa_device_id=0x48"]), "read_RS485_ePump=YES",
    "ftdi_low_latency=NO", "mqtt_address=mqtt://127.0.0.1:1883", "mqtt_aq_topic=aqualinkd", "mqtt_discovery_topic=homeassistant"] + labels
    + (["extended_device_id=0x30"] if mode == "touch" else []) + (["button_01_pumpID=0x78", "button_01_pumpIndex=1"] if has_pump else []) + ([f"iaqtouch_status_secs={status_secs}"] if status_secs != "0" else [])) + "\n")
threading.Thread(target=panel, daemon=True).start()
aq = subprocess.Popen([binary, "-d", "-c", f"{D}/a.conf"], stdout=open(f"{D}/log", "w"), stderr=subprocess.STDOUT)
sent = []
def put(k, v):
    sent.append((time.time(), 0x2c + k, v)); subprocess.run(["mosquitto_pub", "-h", "127.0.0.1", "-t", f"aqualinkd/Aux_D{k+1}/set", "-m", str(int(v))])
time.sleep(35); first = len(sent)
want = {}
if has_pump: time.sleep(30 if nocmd else 130)   # let the pump settle
quiet = time.time()
if mode != "stacked":
    for c in range(0 if nocmd else 48 if mode == "touch" else 24):
        k = c % 6; v = not want.get(k, False); want[k] = v; put(k, v); time.sleep(3 + random.random())
else:
    for c in range(15):
        k = c % 6; v = not want.get(k, False); put(k, v); time.sleep([.1, .2, .3, .4, .5][c % 5]); put(k, not v); want[k] = not v; time.sleep(5)
        if relays[0x2c + k] != want[k]: print(f"  WRONG at {[.1,.2,.3,.4,.5][c%5]} s: {'on->off' if v else 'off->on'} left the relay {'on' if relays[0x2c+k] else 'off'}")
        want[k] = relays[0x2c + k]
        if random.random() < .5 and not want[k]: put(k, True); time.sleep(5); want[k] = relays[0x2c + k]
if has_pump:
    quiet_reads = sum(t >= quiet for t in reads); quiet = time.time() - quiet; pump_at = time.time(); time.sleep(270)
time.sleep(12); alive = aq.poll() is None; stop = True; sub.terminate(); sub.wait()
mq = [l.rstrip("\n").split(" ", 2) for l in open(f"{D}/mqtt.txt")]
print(f"== {name}: alive={alive} commands={len(sent)} adapter sets={len(sets)} relay moves={len(moves)} AllButton keys={len(keys)}")
disc = sorted({t.split('/')[-2].replace('aqualinkd_', '') for _, t, *p in mq if t.startswith('homeassistant/') and p and p[0]})
print("  discovery Aux:", [d for d in disc if d.startswith('Aux')], "| total", len(disc))
if mode != "stacked":
    q = lambda x: (f"n={len(x)} median {sorted(x)[len(x)//2]:.2f} max {max(x):.2f} over1s {sum(y > 1 for y in x)} over3s {sum(y > 3 for y in x)}" if x else "none")
    wire, pub = [], []; miss = 0
    for n, (t, i, v) in enumerate(sent):
        end = next((s[0] for s in sent[n+1:] if s[1] == i), time.time())
        w = [m[0] - t for m in moves if m[1] == i and m[2] == v and t <= m[0] < end]
        p = [float(m[0]) - t for m in mq if m[1] == f"aqualinkd/Aux_D{i-0x2b}" and m[2:] == [str(int(v))] and t <= float(m[0]) < end]
        miss += not w or not p; wire += w[:1]; pub += p[:1]
    print("  relay moved:", q(wire)); print("  MQTT showed it:", q(pub)); print("  commands with no relay move or no MQTT in time:", miss)
flips = 0
for i in range(0x2c, 0x32):
    q = []
    for m in mq:
        if m[1] == f"aqualinkd/Aux_D{i-0x2b}" and (not q or q[-1][1] != m[2]): q.append((float(m[0]), m[2]))
    flips += sum(q[j+2][0] - q[j][0] < 2 for j in range(len(q) - 2))
if mode != "stacked": print("  states published and taken back within 2 s:", flips)
bad = [i for i in range(0x2c, 0x32) if [m[2] for m in mq if m[1] == f"aqualinkd/Aux_D{i-0x2b}"][-1:] != [str(int(relays[i]))]]
print("  last MQTT state differs from relay for:", bad)
if has_pump:
    print(f"  status page reads: {quiet_reads} in {quiet:.0f} s with the pump settled; after it is switched at 0 s:", [round(t - pump_at) for t in reads if t > pump_at])
    print("  pump MQTT:", [(round(float(m[0]) - pump_at), m[1].split("/", 1)[1], m[2]) for m in mq if m[1] in ("aqualinkd/Filter_Pump", "aqualinkd/Filter_Pump/RPM", "aqualinkd/Filter_Pump/Status") and len(m) > 2 and float(m[0]) > pump_at - 1])
    print("  pump before:", [(round(float(m[0]) - pump_at), m[1].split("/", 1)[1], m[2]) for m in mq if m[1] in ("aqualinkd/Filter_Pump/RPM", "aqualinkd/Filter_Pump/Status") and len(m) > 2 and float(m[0]) <= pump_at - 1])
    print("  mask:", sorted({l.strip()[-90:] for l in open(f"{D}/log", errors="replace") if "extended" in l.lower() or "Serial Adapter" in l})[:6])
os.system(f"grep -E 'Error|Warn' {D}/log | grep -v Config | sort | uniq -c | sort -rn | head -5")
aq.kill()
