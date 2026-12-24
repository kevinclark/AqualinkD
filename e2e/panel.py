#!/usr/bin/env python3
"""Fake Jandy RS panel on a pty, for the mqtt_alive_after_panel_read end-to-end test.

Writes the pty's slave path to --path-file, then, to --dest: probes every 0.1 s from the start; from --status-at
seconds on, also a CMD_STATUS (5 LED bytes) every 0.5 s. --status2-at switches to --leds2 (a changed status).
Everything AqualinkD writes back (ACKs) is read and discarded. Prints one line per phase change with a timestamp.
"""
import argparse, os, select, time, tty

DLE, STX, ETX = 0x10, 0x02, 0x03
CMD_PROBE, CMD_STATUS, CMD_MSG = 0x00, 0x02, 0x03

def frame(dest, cmd, data=b""):
    body = bytes([DLE, STX, dest, cmd]) + bytes(data)
    chk = sum(body) & 0xFF
    raw = bytes([dest, cmd]) + bytes(data) + bytes([chk])
    esc = bytearray()
    for b in raw:                      # a DLE inside the packet is sent as DLE NUL (aq_serial.c get_packet)
        esc.append(b)
        if b == DLE:
            esc.append(0x00)
    return bytes([DLE, STX]) + bytes(esc) + bytes([DLE, ETX])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--path-file", required=True)
    ap.add_argument("--dest", type=lambda s: int(s, 0), default=0x0a)
    ap.add_argument("--status-at", type=float, default=8.0)
    ap.add_argument("--leds", default="00 10 00 00 00")   # Filter_Pump LED (aqualinkleds[6]) on
    ap.add_argument("--status2-at", type=float, default=-1)
    ap.add_argument("--leds2", default="00 00 00 00 00")
    ap.add_argument("--duration", type=float, default=30)
    ap.add_argument("--no-status", action="store_true")
    ap.add_argument("--msgs-from", type=float, default=-1)  # from then on, a changing AIR TEMP message every 1 s
    ap.add_argument("--also-probe", type=lambda s: [int(x, 0) for x in s.split(",")], default=[])
    ap.add_argument("--toggle", action="store_true")  # the pump key (0x02) flips the pump, as on a real panel
    ap.add_argument("--loop", type=float, default=-1)  # from then on, a loop of messages (loop start, 3 messages) every 3 s
    a = ap.parse_args()

    master, slave = os.openpty()
    tty.setraw(master)
    os.set_blocking(master, False)
    with open(a.path_file + ".tmp", "w") as f:
        f.write(os.ttyname(slave))
    os.rename(a.path_file + ".tmp", a.path_file)

    leds = bytes.fromhex(a.leds)
    leds2 = bytes.fromhex(a.leds2)
    t0 = time.time()
    next_probe = next_status = next_msg = 0.0
    msg_n = 0
    loop_n = 0; next_loop = 0.0
    phase = None
    buf = b""
    while time.time() - t0 < a.duration:
        now = time.time() - t0
        if now >= next_probe:
            for d in [a.dest] + a.also_probe:
                os.write(master, frame(d, CMD_PROBE))
            next_probe = now + 0.1
        if not a.no_status and now >= a.status_at and now >= next_status:
            cur = leds2 if (a.status2_at >= 0 and now >= a.status2_at) else leds
            p = "status " + cur.hex(" ")
            if p != phase:
                chk = (DLE + STX + a.dest + CMD_STATUS + sum(cur)) & 0xFF
                print(f"{time.time():.3f} panel: now sending {p} (checksum 0x{chk:02x})", flush=True)
                phase = p
            os.write(master, frame(a.dest, CMD_STATUS, cur))
            next_status = now + 0.5
        if a.msgs_from >= 0 and now >= a.msgs_from and now >= next_msg:
            text = f"AIR TEMP {60 + msg_n % 30}`F".ljust(16).encode()
            os.write(master, frame(a.dest, CMD_MSG, b"\x00" + text))
            if msg_n == 0:
                print(f"{time.time():.3f} panel: now sending AIR TEMP messages every 1 s", flush=True)
            msg_n += 1
            next_msg = now + 1.0
        if a.loop >= 0 and now >= a.loop and now >= next_loop:
            if loop_n: os.write(master, frame(a.dest, 0x08))
            for t in ("AIR TEMP 60`F", "12/24/26 THU", "10:15 AM"): os.write(master, frame(a.dest, CMD_MSG, b"\x00" + t.ljust(16).encode()))
            loop_n += 1; next_loop = now + 3.0
            print(f"{time.time():.3f} panel: loop {loop_n}", flush=True)
        r, _, _ = select.select([master], [], [], 0.02)
        if r:
            try:
                buf += os.read(master, 4096)
                while True:                         # AqualinkD's acks: 10 02 00 01 <type> <key>; print any key press
                    i = buf.find(bytes([DLE, STX, 0x00, 0x01]))
                    if i < 0 or len(buf) < i + 6: break
                    if buf[i + 5]: print(f"{time.time():.3f} panel: got key 0x{buf[i+5]:02x} (ack type 0x{buf[i+4]:02x})", flush=True)
                    if a.toggle and buf[i + 5] == 0x02: leds = bytes([leds[0], leds[1] ^ 0x10]) + leds[2:]
                    buf = buf[i + 6:]
            except BlockingIOError:
                pass

if __name__ == "__main__":
    main()
