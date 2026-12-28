#!/usr/bin/env python3
# Stand-in for the aqualinkd service: /api/status, /api/devices, the websocket log switches, and the log lines while they are on.
import base64, hashlib, http.server, json, os, re, socketserver, struct, sys, threading, time
KIND = "@KIND@"; mask = set(); t0 = time.time()
rd = lambda: (open("/tmp/mode").read().strip() if os.path.exists("/tmp/mode") else "auto")
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.headers.get("Upgrade"):
            k = base64.b64encode(hashlib.sha1((self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            self.wfile.write(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {k}\r\n\r\n".encode())
            h = self.rfile.read(2); n = h[1] & 127
            if n == 126: n = struct.unpack(">H", self.rfile.read(2))[0]
            m = self.rfile.read(4); d = json.loads(bytes(b ^ m[i % 4] for i, b in enumerate(self.rfile.read(n))))
            (mask.add if d["uri"].startswith("addlogmask") else mask.discard)(d["value"]); print("WS", d, flush=True); self.close_connection = True; return
        st = {"auto": "Ready", "service": "Service Mode", "timeout": "Timeout Mode"}[rd()] if time.time() - t0 > 5 and KIND != "dead" else "Connecting"
        b = json.dumps({"status": st} if "status" in self.path else {"devices": [{"id": i, "state": "on" if i == "Filter_Pump" else "off"} for i in ("Filter_Pump", "Freeze_Protect", "Aux_D6", "Aux_V6")]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
def logs():
    print("Config mqtt_passwd=SECRET", flush=True)
    while True:
        time.sleep(3)
        if 512 in mask: [print(f"RS Serial: {l} | HEX: 0x10|", flush=True) for l in ("Read  Jandy   packet To 0x48 of type RSSA", "Write Jandy   packet To 0x00 of type Ack", "Read  Jandy   packet To 0x0a of type Status") if KIND != "norecord"]
        if 64 in mask and KIND != "norecord": print("RS SAdptr: Pull from message queue, length 1 0x00|0x01|0x0d|0x05", flush=True)
        if 64 in mask and KIND == "new": print("RS SAdptr: Operating Mode is " + rd().upper(), flush=True)
threading.Thread(target=logs, daemon=True).start()
class T(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True; allow_reuse_address = True
T(("127.0.0.1", 80), H).serve_forever()
