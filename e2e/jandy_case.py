#!/usr/bin/env python3
"""Service and timeout mode against Jandy's own AquaLink RS Simulator (Pwrcntr.exe) under Wine. usage: jandy_case.py <name> <binary> <web> <rs|pda> <helper.exe>
Joins the simulator's COM3 to AqualinkD over two ptys and records every packet both ways."""
import glob, json, os, re, select, subprocess, sys, threading, time, tty, urllib.request
name, binary, web, kind, helper = sys.argv[1:6]; D = f"{os.getcwd()}/out/{name}"; os.makedirs(D, exist_ok=True)
W = os.environ["WINEPREFIX"]; app = [p for p in glob.glob(f"{W}/drive_c/Program Files*/Alwin32") if os.path.isdir(p)][0]
main_id = 0x0b if kind == "rs" else 0x60
def say(*a): print(f"  REC {name}:", *a, flush=True)
# --- the cable: bytes go straight through, packets are logged
pm, ps = os.openpty(); am, asl = os.openpty(); [tty.setraw(f) for f in (pm, ps, am, asl)]
pk = []; seen = {"P": 0.0, "A": 0.0}; t0 = time.time(); raw = open(f"{D}/packets.txt", "w")
def cable():
    buf = {"P": b"", "A": b""}
    while True:
        for fd in select.select([pm, am], [], [], 1)[0]:
            w, out = ("P", am) if fd == pm else ("A", pm); d = os.read(fd, 4096); os.write(out, d); seen[w] = time.time(); buf[w] += d
            while m := re.search(rb"\x10\x02((?:[^\x10]|\x10\x00)*)\x10\x03", buf[w], re.S):
                p = m[1].replace(b"\x10\x00", b"\x10")[:-1]; buf[w] = buf[w][m.end():]; t = time.time() - t0
                pk.append((t, w, p)); raw.write(f"{t:.3f} {w} {p.hex(' ')}\n")
            buf[w] = buf[w][-600:]
threading.Thread(target=cable, daemon=True).start()
# --- Jandy's simulator
def wine(*a, t=60):
    r = subprocess.run(["wine", *a], capture_output=True, text=True, errors="replace", timeout=t); return r.returncode, (r.stdout + (r.stderr if r.returncode else "")).strip()[-300:]
wine("reg", "add", r"HKLM\Software\Wine\Ports", "/v", "COM3", "/d", os.ttyname(ps), "/f"); subprocess.run(["wineserver", "-w"], timeout=60)
c = f"{W}/dosdevices/com3"
if os.path.lexists(c): os.unlink(c)
os.symlink(os.ttyname(ps), c)
pc = subprocess.Popen(["wine", "Pwrcntr.exe", "NO_SLEEP_DELAYS"], cwd=app, stdout=open(f"{D}/wine.txt", "w"), stderr=subprocess.STDOUT)
sio = subprocess.Popen(["wine", "Simio.exe"], cwd=app, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for i in range(30):
    time.sleep(2); r = wine(helper, "status")
    if r[0] == 0: break
say("simulator", r)
if r[0]: sys.exit("simulator window never came up")
say(wine(helper, "model", "B29231 (16 Combo)")); time.sleep(2); say(wine(helper, "port", "COM3")); time.sleep(4)
def on(): t = time.time(); time.sleep(4); return seen["P"] > t
if on(): wine(helper, "power", "toggle"); time.sleep(2); say("power off, silent:", not on())
# --- AqualinkD, waiting for the first probe
open(f"{D}/m.conf", "w").write("user root\nlistener 1883 127.0.0.1\nallow_anonymous true\n"); subprocess.run(["mosquitto", "-c", f"{D}/m.conf", "-d"]); time.sleep(.5)
subprocess.Popen(["mosquitto_sub", "-h", "127.0.0.1", "-v", "-F", "%U %t %p", "-t", "aqualinkd/#"], stdout=open(f"{D}/mqtt.txt", "w"))
open(f"{D}/a.conf", "w").write("\n".join(["listen_address=http://127.0.0.1:8080", f"serial_port={os.ttyname(asl)}", "log_level=INFO", f"web_directory={web}",
    "panel_type=" + ("RS-16 Combo" if kind == "rs" else "PD-16 Combo"), f"device_id=0x{main_id:02x}", "rssa_device_id=0x48", *(["report_zero_spa_temp=yes", "report_zero_pool_temp=yes"] if os.environ.get("ZERO") else []), *(["report_zero_spa_temp=no", "report_zero_pool_temp=no"] if os.environ.get("HIDE") else []), "ftdi_low_latency=NO", "sync_panel_time=no",
    "mqtt_address=mqtt://127.0.0.1:1883", "mqtt_aq_topic=aqualinkd"]) + "\n")
aq = subprocess.Popen([binary, "-d", "-c", f"{D}/a.conf"], stdout=open(f"{D}/log", "w"), stderr=subprocess.STDOUT); time.sleep(2)
say(wine(helper, "power", "toggle")); say("power on:", on())
def status():
    try: return json.load(urllib.request.urlopen("http://127.0.0.1:8080/api/status", timeout=3)).get("status")
    except Exception as e: return type(e).__name__
end = time.time() + 180
while time.time() < end and status() != "Ready": time.sleep(2)
say("AqualinkD status", status(), f"after {time.time()-t0:.0f}s"); time.sleep(60)
# --- temperatures: what the panel tells the adapter, and what AqualinkD publishes, with the pump and spa off and on
if os.environ.get("TEMPS"):
    def put(k, v): subprocess.run(["mosquitto_pub", "-h", "127.0.0.1", "-t", f"aqualinkd/{k}/set", "-m", v])
    marks = [(0.0, "start-up", None, None), (time.time() - t0, "all off", None, None)]; time.sleep(60)
    for n, k, v in (("pump on", "Filter_Pump", "1"), ("spa on", "Spa", "1"), ("spa off", "Spa", "0"), ("pump off", "Filter_Pump", "0")):
        marks.append((time.time() - t0, n, k, v)); put(k, v); time.sleep(70)
    end = time.time() - t0; alive = aq.poll() is None; aq.terminate(); ms = []
    for l in open(f"{D}/mqtt.txt"):
        x = l.rstrip("\n").split(" ", 2)
        if len(x) > 2 and re.search(r"temperature|SWG/PPM|^aqualinkd/(Filter_Pump|Spa)$", x[1], re.I): ms.append((float(x[0]) - t0, x[1].split("/", 1)[1], x[2]))
    print(f"RESULT {name}: alive={alive}, {len(pk)} packets")
    for i, m in enumerate(marks):
        e = marks[i+1][0] if i + 1 < len(marks) else end; q = {}; b = {}; txt = {}
        for t, w, d in pk:
            if not m[0] <= t < e: continue
            if w == "P" and d[0] == 0x48 and d[1] == 0x13 and d[2] in (1, 8, 9, 0x0b, 0x0c, 0x10): q.setdefault(d.hex(" "), []).append(round(t - m[0], 1))
            if w == "P" and d[0] == 0x48 and d[1] not in (0, 2, 7, 0x13): b.setdefault(d.hex(" "), []).append(round(t - m[0], 1))
            if w == "P" and d[0] == main_id and d[1] == 3 and b"TEMP" in d: txt.setdefault(re.sub(rb"[^ -~]", b"", d[3:]).decode().strip(), []).append(round(t - m[0], 1))
        f = lambda z: {k: (len(v), v[:3]) for k, v in z.items()}
        print(f"RESULT {name} {m[1]:9} to adapter {f(q)} other {f(b)} | panel text {f(txt)}")
        print(f"RESULT {name}   published {[(round(t - m[0], 1), k, v) for t, k, v in ms if m[0] <= t < e][:24]}")
    os.system(f"grep -aE 'Temp is|Salt' {D}/log | sed -E 's/^[^A-Z]*//' | sort | uniq -c | head -20 | sed 's/^/RESULT {name} log /'")
    for p in (pc, sio): p.terminate()
    sys.exit()
# --- the modes, in the order the panel's button goes round
marks = []; polls = []
def poll():
    while True: polls.append((time.time() - t0, status())); time.sleep(1)
threading.Thread(target=poll, daemon=True).start()
marks.append((time.time() - t0, "auto (start)")); time.sleep(60)
for m, s in (("service", 80), ("timeout", 80), ("auto", 80), ("timeout", 80), ("auto", 80)):
    marks.append((time.time() - t0, m)); say(wine(helper, "mode", m)); time.sleep(s)
end = time.time() - t0; alive = aq.poll() is None; aq.terminate()
sm = [(float(a[0]) - t0, a[1].split("/", 1)[1], a[2]) for a in (l.rstrip("\n").split(" ", 2) for l in open(f"{D}/mqtt.txt")) if "service_mode" in a[1].lower() and len(a) > 2]
print(f"RESULT {name}: alive={alive}, {len(pk)} packets")
for i, (t, m) in enumerate(marks):
    e = marks[i+1][0] if i + 1 < len(marks) else end; P = [p for p in pk if t <= p[0] < e]
    to = [p for _, w, p in P if w == "P" and p[0] == 0x48]; ask = sum(w == "A" and len(p) >= 4 and p[2:4] == b"\x0d\x05" for _, w, p in P)
    ans = {}
    for tt, w, p in P:
        if w == "P" and p[0] == 0x48 and len(p) > 2 and p[1] == 0x13 and p[2] == 0x0d: ans.setdefault(p.hex(" "), []).append(round(tt - t))
    cmds = {}
    for p in to: cmds[f"{p[1]:02x}"] = cmds.get(f"{p[1]:02x}", 0) + 1
    st = [s for i2, (x, s) in enumerate(polls) if t <= x < e and (i2 == 0 or polls[i2-1][1] != s or polls[i2-1][0] < t)]
    ch = [(round(x - t, 1), k, v) for x, k, v in sm if t <= x < e]
    txt = sorted({re.sub(rb"[^ -~]", b"", p[2:]).decode().strip() for _, w, p in P if w == "P" and p[0] == main_id and p[1] in (3, 4) and re.search(rb"SERVICE|TIME", p)})
    print(f"RESULT {name} panel {m:12} {e-t:.0f}s: asked {ask}, answers {({k: (len(v), v[:3]) for k, v in ans.items()})}, polls to 0x48 {cmds}")
    print(f"RESULT {name}   status {st[:16]}, Service_Mode changes {len(ch)}: {ch[:12]}, panel text {txt[:5]}")
os.system(f"grep -aE 'Operating Mode|Service Mode|Timeout Mode|Panel (REV|type)|rror' {D}/log | sed -E 's/^[^A-Z]*//' | sort | uniq -c | sort -rn | head -12 | sed 's/^/  REC {name} log /'")
for p in (pc, sio): p.terminate()
