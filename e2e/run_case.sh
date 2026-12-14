#!/bin/bash
# One end-to-end case: fresh mosquitto (retained Alive seeded "1", as a previous run leaves it), the fake panel on a
# pty, AqualinkD built from one ref, and a subscriber recording Alive and Filter_Pump with timestamps.
# usage: run_case.sh <name> <aqualinkd binary> <web dir> <seconds> "<extra conf lines>" [panel.py args...]
set -u
NAME=$1 BIN=$2 WEB=$3 SECS=$4 EXTRA=$5; shift 5
D=$PWD/out/$NAME; mkdir -p "$D"; rm -f "$D"/*; : > "$D/broker.txt"
pkill -x mosquitto; sleep 0.5
printf 'listener 1883 127.0.0.1\nallow_anonymous true\npersistence false\n' > "$D/mosq.conf"
mosquitto -c "$D/mosq.conf" -d; sleep 0.5
mosquitto_pub -h 127.0.0.1 -r -t aqualinkd/Alive -m 1
mosquitto_pub -h 127.0.0.1 -r -t aqualinkd/Filter_Pump -m 0
mosquitto_sub -h 127.0.0.1 -v -F '%U %t %p' -t aqualinkd/Alive -t aqualinkd/Filter_Pump > "$D/mqtt.txt" &
SUB=$!
python3 -I "$(dirname "$0")/panel.py" --path-file "$D/pty" --duration $((SECS + 5)) "$@" > "$D/panel.txt" &
PANEL=$!
until [ -s "$D/pty" ]; do sleep 0.1; done
cat > "$D/aqualinkd.conf" <<CONF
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
date +"%s.%N aqualinkd: start" > "$D/start.txt"
"$BIN" -d -c "$D/aqualinkd.conf" > "$D/aqualinkd.log" 2>&1 &
AQ=$!
if [ -n "${RESTART_BROKER_AT:-}" ]; then   # drop and restore the broker (retained messages lost) mid-run
  sleep "$RESTART_BROKER_AT"
  kill $SUB; pkill -x mosquitto; date +"%s.%N broker: stopped" >> "$D/broker.txt"; sleep 2
  mosquitto -c "$D/mosq.conf" -d; sleep 0.3
  mosquitto_sub -h 127.0.0.1 -v -F '%U %t %p' -t aqualinkd/Alive -t aqualinkd/Filter_Pump >> "$D/mqtt.txt" &
  SUB=$!
  date +"%s.%N broker: restarted (empty)" >> "$D/broker.txt"
  sleep "$(python3 -c "print($SECS - $RESTART_BROKER_AT - 2.3)")"
else
  sleep "$SECS"
fi
kill $AQ; wait $AQ 2>/dev/null
kill $SUB $PANEL 2>/dev/null; wait 2>/dev/null
python3 -I "$(dirname "$0")/timeline.py" "$D"
