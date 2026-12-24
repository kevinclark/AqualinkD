#!/bin/bash
# usage: startup_case.sh <name> <binary> <web> <extra conf> <send Filter_Pump/set 1 at, or -> [panel args]; prints every topic published, by phase
set -u; NAME=$1 BIN=$2 WEB=$3 EXTRA=$4 CMDAT=$5; shift 5; D=$PWD/out/$NAME; mkdir -p "$D"
printf 'user root\nlistener 1883 127.0.0.1\nallow_anonymous true\n' > "$D/m.conf"; mosquitto -c "$D/m.conf" -d; sleep 0.5
mosquitto_sub -h 127.0.0.1 -v -F '%U %t %p' -t 'aqualinkd/#' > "$D/mqtt.txt" &
python3 -I "$(dirname "$0")/panel.py" --path-file "$D/pty" --duration 25 "$@" > "$D/panel.txt" &
until [ -s "$D/pty" ]; do sleep 0.1; done
cat > "$D/a.conf" <<CONF
listen_address=http://127.0.0.1:8080
serial_port=$(cat "$D/pty")
log_level=NOTICE
web_directory=$WEB
panel_type = RS-16 Combo
device_id=0x0a
ftdi_low_latency=NO
mqtt_address=mqtt://127.0.0.1:1883
mqtt_aq_topic=aqualinkd
$(printf '%b' "$EXTRA")
CONF
T0=$(date +%s.%N); "$BIN" -d -c "$D/a.conf" > "$D/log" 2>&1 & AQ=$!
if [ "$CMDAT" != - ]; then IFS=, ; for c in $CMDAT; do ( sleep "${c%%:*}"; r=${c#*:}; mosquitto_pub -h 127.0.0.1 -t "aqualinkd/${r%%:*}/set" -m "${r##*:}" ) & done; unset IFS; fi
sleep 18; T1=$(date +%s.%N)
python3 -I - "$D" $T0 $T1 "$NAME" <<'P'
import sys
d,t0,t1,n=sys.argv[1],float(sys.argv[2]),float(sys.argv[3]),sys.argv[4]
st=[float(l.split()[0])-t0 for l in open(d+'/panel.txt') if 'now sending status' in l][0]
b,a=[],[]
for l in open(d+'/mqtt.txt'):
    x=l.rstrip('\n').split(' ',2); t=float(x[0])-t0
    if 0<=t<t1-t0: (b if t<st else a).append(f"{x[1][10:]}={x[2] if len(x)>2 else ''}")
print(f"## {n}: first status at {st:.2f}s"); print("BEFORE:", len(b), " ; ".join(b)); print("AFTER:", len(a), " ; ".join(a))
for l in open(d+'/panel.txt'):
    if 'got key' in l and '0x05' not in l or 'now sending' in l or 'loop 2' in l: ts,r=l.split(maxsplit=1); print(f"PANEL {float(ts)-t0:.2f}", r.strip())
P
grep -E "Filter|WARN|ERR|Error|Warn" "$D/log" | grep -v "Config" | head -12
kill $AQ
