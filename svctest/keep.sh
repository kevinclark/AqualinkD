#!/bin/bash
# The test build stays until the test is done or 20 h have passed, whichever is first. As root, once Home Assistant reads right.
. /home/pi/svctest/lib.sh
exec 9>$D/rollback.lock; flock -n 9 || { log "keep: a rollback is running"; exit 1; }
[ "$(status)" = Ready ] && [ "$(md5of $BIN)" = $NEW ] || { log "keep: not the test build, Ready"; exit 1; }
systemctl reset-failed svctest-deadline svctest-deadline.timer svctest-watch svctest-web svctest-finish 2>/dev/null
systemctl is-active -q svctest-deadline.timer || systemd-run -q --unit svctest-deadline --on-active=${DEADLINE:-20h} --timer-property=AccuracySec=1s $D/rollback.sh deadline
systemctl is-active -q svctest-deadline.timer || { log "keep: NO DEADLINE, backstop left on"; exit 1; }
systemctl is-active -q svctest-watch || systemd-run -q --unit svctest-watch $D/watch.sh
systemctl is-active -q svctest-web || systemd-run -q --unit svctest-web -p RuntimeMaxSec=48h -p DynamicUser=yes -p ProtectHome=tmpfs -p BindReadOnlyPaths=$OUT python3 -I -m http.server 8099 -d $OUT
sleep 2; systemctl is-active -q svctest-watch || { log "keep: NO WATCHER, backstop left on"; exit 1; }
touch $D/kept; systemctl stop svctest-backstop.timer; log "KEPT until the test or the deadline; watch $(systemctl is-active svctest-watch), web $(systemctl is-active svctest-web)"
