#!/usr/bin/python3 -I
# Send one JSON text message to AqualinkD's websocket on 127.0.0.1:80 (stdlib only), print what comes back in 2 s.
# Usage: ws.py '{"uri":"addlogmask/0x28 0x2a","value":512}'
import base64, os, socket, struct, sys, time
msg = sys.argv[1].encode()
s = socket.create_connection(("127.0.0.1", 8080), timeout=5)
key = base64.b64encode(os.urandom(16)).decode()
s.sendall(("GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
head = b""
while b"\r\n\r\n" not in head:
    c = s.recv(1024)
    if not c: sys.exit("ws: closed during handshake")
    head += c
if b" 101 " not in head.split(b"\r\n")[0]: sys.exit("ws: no 101: " + head.split(b"\r\n")[0].decode())
mask = os.urandom(4); n = len(msg)
hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(msg)))
s.settimeout(0.5); t = time.time(); got = 0
while time.time() - t < 2:
    try:
        c = s.recv(65536)
        if not c: break
        got += len(c)
    except socket.timeout: pass
s.sendall(bytes([0x88, 0x80]) + os.urandom(4)); s.close()
print(f"ws: sent {n} bytes, {got} bytes back")
