# Service mode test on the pool panel for aqualinkd/AqualinkD#599. The conf is not touched. Steps and reasons: README.md
D=/home/pi/svctest; LOG=$D/run.log; OUT=$D/out; API=http://127.0.0.1/api; CONF=/etc/aqualinkd.conf; BIN=/usr/local/bin/aqualinkd
OLD=46a07445e132564bd0e65bc146b3abfe; NEW=200950f8cdeb810da27dea09bdb66f24   # 905b65f, 85cd322
log(){ echo "$(date '+%F %T') $*" | tee -a $LOG; }
md5of(){ md5sum < "$1" | cut -d' ' -f1; }
status(){ curl -s -m 4 $API/status | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["status"])' 2>/dev/null; }
devs(){ curl -s -m 8 $API/devices; }
ready_wait(){ local t=$(date +%s); while [ $(( $(date +%s) - t )) -lt "$1" ]; do case "$(status)" in Ready|"Service Mode"|"Timeout Mode") return 0;; esac; sleep 3; done; return 1; }
put(){ cp "$1" "$BIN.new" && chmod --reference="$BIN" "$BIN.new" && mv "$BIN.new" "$BIN" && [ "$(md5of $BIN)" = "$(md5of "$1")" ]; }
ws(){ python3 -I $D/ws.py "$1" >> $LOG 2>&1; }
near_edge(){ local m=$(( 10#$(date +%H) * 60 + 10#$(date +%M) )) e; for e in ${EDGES:-130 480 510 540 630 660 1020 1200 1390}; do [ $m -ge $(( e - 7 )) ] && [ $m -le $(( e + 3 )) ] && return 0; done; return 1; }  # 02:10 08:00 08:30 09:00 10:30 11:00 17:00 20:00 23:10
# Runtime only, gone at the next AqualinkD start: 64 = the adapter's mode replies as text, 512 = raw packets to the adapter and AllButton IDs
AB=$(sed -n 's/^ *device_id *= *\(0x[0-9a-fA-F]*\).*/\1/p' $CONF | head -1); SA=$(sed -n 's/^ *rssa_device_id *= *\(0x[0-9a-fA-F]*\).*/\1/p' $CONF | head -1)
raw_on(){ ws '{"uri":"addlogmask","value":64}'; ws "{\"uri\":\"addlogmask/$SA $AB\",\"value\":512}"; }
raw_off(){ local v; for v in 512 512 64 64; do ws "{\"uri\":\"removelogmask\",\"value\":$v}"; done; }
asked(){ grep -c "Pull from message queue.*0x0d|0x05" "$1"; }   # mode questions sent
# Only packet and mode lines leave the journal: the start-up lines can hold conf values
save(){ journalctl -u aqualinkd --since "$1" --no-pager -o short-precise | grep -E 'packet To|RS SAdptr:|AllButton: AqualinkD set to' > "$OUT/$2"; }
