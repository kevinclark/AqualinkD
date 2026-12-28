#!/usr/bin/env python3
"""Service and timeout mode end to end. usage: svc_case.py <name> <binary> <web> <rs|pda>
The fake panel: auto, SERVICE at 50 s, auto at 110, TIMEOUT at 170, auto at 230, end at 290. It polls the RS Serial Adapter every
0.1 s and answers an operating mode query (0x0d) with 0, 1 or 2. rs: it also sends AllButton messages every 2 s, only the
"... MODE IS ACTIVE" one while in that mode. pda: only probes at 0x60. ASSUMED: a panel in service mode still polls the adapter."""
import os, re, select, subprocess, sys, threading, time, tty
name, binary, web, kind = sys.argv[1:5]; D = f"{os.getcwd()}/out/{name}"; os.makedirs(D, exist_ok=True)
SCHED = [(0, 0), (50, 1), (110, 0), (170, 2), (230, 0)]; END = 290; main_id = 0x08 if kind == "rs" else 0x60
def frame(dest, cmd, data=b""):
    raw = bytes([dest, cmd]) + bytes(data); raw += bytes([(0x12 + sum(raw)) & 0xFF])
    return b"\x10\x02" + raw.replace(b"\x10", b"\x10\x00") + b"\x10\x03"
master, slave = os.openpty(); tty.setraw(master); tty.setraw(slave); queries = []; stop = False
def ask(f, wait=0.04):
    while select.select([master], [], [], 0)[0]: os.read(master, 4096)
    os.write(master, f); buf = b""; end = time.time() + wait
    while time.time() < end:
        if select.select([master], [], [], 0.005)[0]: buf += os.read(master, 4096)
        m = re.search(rb"\x10\x02\x00\x01(.)(.).\x10\x03", buf.replace(b"\x10\x00", b"\x10"), re.S)
        if m: return m[1][0], m[2][0]
t0 = time.time(); el = lambda: time.time() - t0
def mode(): return [m for t, m in SCHED if el() >= t][-1]
def panel():
    nxt = dict(a=0, s=0, l=0)
    while not stop:
        now = el()
        if now < 6: ask(frame(main_id, 0)); ask(frame(0x48, 0)); time.sleep(0.05); continue
        if now >= nxt['s']: ask(frame(main_id, 2 if kind == "rs" else 0, bytes(5) if kind == "rs" else b"")); nxt['s'] = now + 0.5
        if kind == "rs" and now >= nxt['l']:
            ask(frame(0x08, 8)); m = mode()
            for t in (("AIR TEMP 60`F", "12/24/26 THU", "10:15 AM") if m == 0 else ("SERVICE MODE IS ACTIVE" if m == 1 else "TIMEOUT MODE IS ACTIVE",)):
                if len(t) <= 16: ask(frame(0x08, 3, b"\0" + t.ljust(16).encode()))
                else:            # a long message comes in 16-character parts, numbered from 1
                    for n in range(0, len(t), 16): ask(frame(0x08, 4, bytes([n // 16 + 1]) + t[n:n+16].ljust(16).encode()))
            nxt['l'] = now + 2
        if now >= nxt['a']:
            r = ask(frame(0x48, 2, bytes(5))); nxt['a'] = now + 0.1
            if r == (0x0d, 0x05): queries.append((round(el()), mode())); os.write(master, frame(0x48, 0x13, bytes([0x0d, 0, mode(), 0])))
        time.sleep(0.005)
open(f"{D}/m.conf", "w").write("user root\nlistener 1883 127.0.0.1\nallow_anonymous true\n")
subprocess.run(["mosquitto", "-c", f"{D}/m.conf", "-d"]); time.sleep(.5)
sub = subprocess.Popen(["mosquitto_sub", "-h", "127.0.0.1", "-v", "-F", "%U %t %p", "-t", "aqualinkd/#"], stdout=open(f"{D}/mqtt.txt", "w"))
open(f"{D}/a.conf", "w").write("\n".join(["listen_address=http://127.0.0.1:8080", f"serial_port={os.ttyname(slave)}", "log_level=INFO", f"web_directory={web}",
    "panel_type=" + ("RS-8 Combo" if kind == "rs" else "PDA-8 Combo"), f"device_id=0x{main_id:02x}", "rssa_device_id=0x48", "ftdi_low_latency=NO",
    "mqtt_address=mqtt://127.0.0.1:1883", "mqtt_aq_topic=aqualinkd"]) + "\n")
threading.Thread(target=panel, daemon=True).start()
aq = subprocess.Popen([binary, "-d", "-c", f"{D}/a.conf"], stdout=open(f"{D}/log", "w"), stderr=subprocess.STDOUT)
time.sleep(20)
for m in ('{"uri":"addlogmask","value":64}', '{"uri":"addlogmask/0x48 0x08","value":512}'): subprocess.run([sys.executable, "-I", "e2e/ws.py", m])
time.sleep(END - 24); alive = aq.poll() is None; stop = True; sub.terminate(); sub.wait(); aq.kill()
sm = [(float(a[0]) - t0, a[2]) for a in (l.rstrip("\n").split(" ", 2) for l in open(f"{D}/mqtt.txt")) if "service_mode" in a[1].lower() and len(a) > 2]
print(f"== {name}: alive={alive}, operating mode queries {len(queries)}")
for i, (t, m) in enumerate(SCHED):
    e = SCHED[i+1][0] if i + 1 < len(SCHED) else END; seg = [(round(x - t, 1), v) for x, v in sm if t <= x < e]; last = [v for x, v in sm if x < e][-1:]
    print(f"  panel {['AUTO','SERVICE','TIMEOUT'][m]:8} {t:3}-{e:3}s: ends as {last}, queries {sum(t <= q[0] < e for q in queries)}, changes {len(seg)}: {seg[:14]}")
os.system(f"grep -E 'Operating Mode|Service Mode|Timeout Mode' {D}/log | sed 's/^.*RS/RS/' | sort | uniq -c; grep -E 'Error' {D}/log | sort | uniq -c | sort -rn | head -4")

L = open(f"{D}/log", errors="replace").read()
for p in (r"Pull from message queue.*0x0d\|0x05", r"Write.*packet To 0x00 ", r"Read.*packet To 0x48 ", r"Read.*packet To 0x08 ", r"Read.*packet To 0x00 ", r"packet To 0x(?!48|08|00)", r"Operating Mode is \w+"):
    h = re.findall(".*" + p + ".*", L); print(f"  REC {len(h):5} {p}  e.g. {h[0][:170] if h else None}")
i = L.find("0x0d|0x05"); print("  REC around the first question:"); [print("  REC  ", x[:170]) for x in L[i-150:i+900].splitlines()]
