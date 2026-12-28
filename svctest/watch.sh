#!/bin/bash
# Waits for the panel to go to service or timeout, records packets until it has been in auto for 6 min, writes out/live.txt all along.
# When both modes have been seen, puts 905b65f back. Sends nothing to the panel. Started by keep.sh.
. /home/pi/svctest/lib.sh
trap '[ -z "$rec" ] || save "$S" $rec; raw_off; exit 1' TERM INT HUP   # stopped half way: keep what there is
AUTO_HOLD=${AUTO_HOLD:-360}; rec=; n=0; seen=; last=; auto=$(date +%s); mode=auto
say(){ echo "$(date '+%T') mode=$mode recording=${rec:-no} seen=[$seen ] ${cnt:-}" > $OUT/live.tmp; mv $OUT/live.tmp $OUT/live.txt; }
log "watch: waiting for service mode"
while :; do
  case "$(status)" in "Service Mode") mode=service;; "Timeout Mode") mode=timeout;; Ready) mode=auto;; esac   # anything else says nothing about it
  [ "$mode" = "$last" ] || { log "watch: mode $mode"; last=$mode; }
  if [ $mode != auto ]; then
    auto=
    [ -n "$rec" ] || { n=$((n+1)); rec=visit-$n.txt; S=$(date -d '30 seconds ago' '+%F %T'); raw_on; log "watch: recording $rec"; }
    case "$seen" in *$mode*) ;; *) seen="$seen $mode";; esac
  else
    [ -n "$auto" ] || auto=$(date +%s)
    if [ -n "$rec" ] && [ $(( $(date +%s) - auto )) -ge $AUTO_HOLD ]; then
      raw_off; save "$S" $rec; log "watch: $rec has $(grep -c 'packet To' $OUT/$rec) packets, adapter said: $(grep -o 'Operating Mode is [A-Z]*' $OUT/$rec | sort | uniq -c | tr -s ' \n' ' ')"
      rec=
      case "$seen" in *service*timeout*|*timeout*service*) say; log "watch: both modes seen, going back"; touch $D/done; exec systemd-run -q --unit svctest-finish $D/rollback.sh finished;; esac
      log "watch: only$seen so far, still waiting"
    fi
  fi
  # every 10 s while recording: what is in the file so far
  if [ -n "$rec" ] && [ $(( $(date +%s) - ${saved:-0} )) -ge 10 ]; then save "$S" $rec; saved=$(date +%s)
    cnt="packets=$(grep -c 'packet To' $OUT/$rec) asked=$(asked $OUT/$rec) $(grep -o 'Operating Mode is [A-Z]*' $OUT/$rec | sort | uniq -c | awk '{print $5"="$1}' | tr '\n' ' ')"; fi
  if systemctl is-active -q aqualinkd; then up=$(date +%s); elif [ $(( $(date +%s) - ${up:-0} )) -ge 60 ]; then
    log "watch: aqualinkd has been down for 60 s"; [ -z "$rec" ] || save "$S" $rec; exec systemd-run -q --unit svctest-finish $D/rollback.sh crashed; fi
  say; sleep 2
done
