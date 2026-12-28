#!/bin/bash
# Put the test build in place of 905b65f: stops and starts the aqualinkd service once, then proves the adapter answers the mode question
# in auto. Any failure puts 905b65f back at once, and so does the backstop 15 min later unless keep.sh has run.
# As root, detached: systemd-run --unit svctest-run /home/pi/svctest/install.sh <today, YYYY-MM-DD>
. /home/pi/svctest/lib.sh
die(){ log "STOPPED before any change: $*"; exit 1; }
[ "$1" = "$(date +%F)" ] || die "date argument is '$1', not today"
near_edge && die "too close to a schedule edge"
[ "$(md5of $BIN)" = $OLD ] || die "not build 905b65f"
[ "$(md5of $D/aqualinkd-new)" = $NEW ] || die "new build md5"
[ "$(status)" = Ready ] || die "not Ready"
[ -n "$AB" ] && [ -n "$SA" ] || die "IDs not found in the conf"
cp $BIN $D/aqualinkd-old && [ "$(md5of $D/aqualinkd-old)" = $OLD ] || die backup
C=$(md5of $CONF); mkdir -p $OUT; devs > $D/devices-before.json
python3 -I -c 'import json,sys; i={x["id"] for x in json.load(open(sys.argv[1]))["devices"]}; sys.exit(not {"Filter_Pump","Freeze_Protect","Aux_D6","Aux_V6"}<=i)' $D/devices-before.json || die "device list"
rm -f $D/kept $D/done; systemctl reset-failed svctest-backstop svctest-backstop.timer 2>/dev/null
systemd-run -q --unit svctest-backstop --on-active=15min --timer-property=AccuracySec=1s $D/rollback.sh backstop && systemctl is-active -q svctest-backstop.timer || die "backstop"
# the timers above are gone after a reboot of the Pi: this one is not, and goes back at the next boot
printf '[Unit]\nAfter=aqualinkd.service network-online.target\n[Service]\nType=oneshot\nExecStart=%s/rollback.sh boot\n[Install]\nWantedBy=multi-user.target\n' $D > /etc/systemd/system/svctest-boot.service && systemctl daemon-reload && systemctl enable -q svctest-boot || die "boot unit"
bad(){ trap '' TERM INT HUP; log "FAILED: $*, going back"; $D/rollback.sh failed; exit 1; }
trap 'bad signal' TERM INT HUP
log "start; on now: $(python3 -I -c 'import json,sys; print(*[x["id"] for x in json.load(open(sys.argv[1]))["devices"] if x["state"]=="on"])' $D/devices-before.json)"
systemctl stop aqualinkd || bad stop; sleep 4
put $D/aqualinkd-new || bad binary
J=$(date '+%F %T'); T=$(date +%s); systemctl start aqualinkd || bad start
ready_wait 110 || bad "not Ready in 110 s"
log "Ready $(( $(date +%s) - T )) s after start"
e=$(journalctl -u aqualinkd --since "$J" --no-pager -o cat | grep -E 'Config error|Error with|Unknown config parameter|Segmentation|core dumped'); [ -z "$e" ] || bad "start-up errors: $(echo "$e" | head -3 | tr '\n' ';')"
B=$(date '+%F %T'); raw_on
sleep 40
cmp_states(){ devs > $D/devices-after.json; python3 -I - $D <<'P'
import json,sys
a,b=[{x["id"]:(x.get("state"),x.get("Pump_Status")) for x in json.load(open(f"{sys.argv[1]}/devices-{w}.json"))["devices"]} for w in("before","after")]
print(" ".join(f"{k}:{a[k]}->{b.get(k)}" for k in a if a[k]!=b.get(k)) or "same")
P
}
# some devices are only listed once their page has been read (12-24: freeze protect after 45-48 s)
for k in 1 2 3 4 5; do d=$(cmp_states 2>/dev/null); [ "$d" = same ] && break; log "states (try $k): ${d:-no answer}"; sleep 15; done
[ "$d" = same ] || bad "states differ: ${d:-no answer}"
# The go/no-go for the visit: does the real panel answer the question at all?
for k in $(seq 12); do save "$B" baseline.txt; n=$(grep -c 'Operating Mode is AUTO' $OUT/baseline.txt); [ "$n" -ge 2 ] && break; sleep 10; done
raw_off; save "$B" baseline.txt
log "in auto the adapter answered AUTO $n times, any other mode $(grep -c 'Operating Mode is [ST]' $OUT/baseline.txt) times, $(grep -c 'packet To' $OUT/baseline.txt) packets recorded"
q=$(asked $OUT/baseline.txt); log "asked $q times"
[ "$q" -ge 1 ] && grep -q 'Write.*packet To 0x00' $OUT/baseline.txt && grep -qi "packet To $SA " $OUT/baseline.txt && grep -qi "packet To $AB " $OUT/baseline.txt || bad "the RECORDING doesn't work, this says nothing about the panel"
[ "$n" -ge 2 ] || bad "asked $q times, the adapter didn't answer AUTO twice"
[ "$(systemctl is-active aqualinkd)" = active ] && [ "$(md5of $BIN)" = $NEW ] && [ "$(md5of $CONF)" = $C ] || bad "read-back"
log "IN PLACE, states as before; run keep.sh to stay"
