#!/bin/bash
# Build 905b65f back. Safe to run twice. As root: rollback.sh hand
trap '' TERM INT HUP
. /home/pi/svctest/lib.sh
# nobody is waiting: not across a schedule edge, and not in the middle of service mode (at most 3 h);
# before the lock, so that a rollback by hand never has to wait for it
case "$1" in deadline|finished)
  for k in $(seq 360); do near_edge || case "$(status)" in "Service Mode"|"Timeout Mode") ;; *) break;; esac; sleep 30; done;; esac
exec 9>$D/rollback.lock; flock 9
[ "$1" = backstop ] && [ -f $D/kept ] && { log "backstop: kept, nothing to do"; exit 0; }
[ "$(md5of $D/aqualinkd-old)" = $OLD ] || { log "rollback: BACKUP WRONG, nothing done"; systemctl start aqualinkd; exit 1; }
log "rollback: start ($1)"
systemctl stop svctest-watch 2>/dev/null
if [ "$(md5of $BIN)" != $OLD ]; then systemctl stop aqualinkd; sleep 4; put $D/aqualinkd-old || log "rollback: FILE NOT BACK"; fi
systemctl start aqualinkd; ready_wait 240 && r=yes || r=no
[ "$(md5of $BIN)" = $OLD ] && { systemctl disable -q svctest-boot 2>/dev/null; rm -f /etc/systemd/system/svctest-boot.service; }
log "rollback: ready=$r bin=$(md5of $BIN | cut -c1-8)"
[ "$1" = backstop ] || systemctl stop svctest-backstop.timer 2>/dev/null
[ "$1" = deadline ] || systemctl stop svctest-deadline.timer 2>/dev/null
[ -d $OUT ] && echo "$(date '+%T') build $(md5of $BIN | cut -c1-8) ready=$r ($1)" > $OUT/live.txt
[ $r = yes ] && [ "$(md5of $BIN)" = $OLD ]
