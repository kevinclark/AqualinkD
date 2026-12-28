#!/bin/bash
# As root on a throwaway Ubuntu runner: the real scripts, systemd and journal, with a stand-in service. run.sh <case>
H=$(cd "$(dirname "$0")" && pwd); D=/home/pi/svctest; mkdir -p $D; cp $H/*.sh $H/ws.py $D/; rm $D/run.sh
mk(){ sed "s/@KIND@/$1/" $H/fake.py; }
mk old > /usr/local/bin/aqualinkd; chmod 755 /usr/local/bin/aqualinkd
case $1 in noanswer) mk mute;; dead) mk dead;; norecord) mk norecord;; *) mk new;; esac > $D/aqualinkd-new
O=$(md5sum < /usr/local/bin/aqualinkd | cut -d' ' -f1); N=$(md5sum < $D/aqualinkd-new | cut -d' ' -f1)
sed -i "s/^OLD=[0-9a-f]*; NEW=[^ ]*/OLD=$O; NEW=$N/; s/\${EDGES:-[^}]*}/\${EDGES:-}/" $D/lib.sh
sed -i 's/:-360}/:-40}/' $D/watch.sh; sed -i 's/on-active=15min/on-active=5min/' $D/install.sh; [ $1 = deadline ] && sed -i 's/:-20h}/:-100s}/' $D/keep.sh
printf 'device_id=0x0a\nrssa_device_id=0x48\nmqtt_passwd=SECRET\n' > /etc/aqualinkd.conf
printf '[Service]\nExecStart=/usr/bin/python3 /usr/local/bin/aqualinkd\n' > /etc/systemd/system/aqualinkd.service; systemctl daemon-reload; systemctl start aqualinkd; sleep 8
now(){ [ "$(md5sum < /usr/local/bin/aqualinkd | cut -d' ' -f1)" = $1 ] && [ "$(systemctl is-active aqualinkd)" = active ]; }
ok(){ if eval "$2"; then echo "RESULT ok   $1"; else echo "RESULT FAIL $1"; fi; }
if [ $1 = refuse ]; then $D/install.sh 2020-01-01; ok "wrong date refused" "now $O && [ ! -e $D/aqualinkd-old ]"; sed -i "s/\${EDGES:-}/$(( 10#$(date +%H) * 60 + 10#$(date +%M) ))/" $D/lib.sh; $D/install.sh $(date +%F); ok "schedule edge refused" "now $O && [ ! -e $D/aqualinkd-old ]"; exit; fi
systemd-run -q --wait --unit svctest-run $D/install.sh $(date +%F); r=$?
case $1 in
noanswer|dead|norecord) [ $1 = noanswer ] && ok "says the adapter didn't answer" "grep -q \"didn't answer AUTO\" $D/run.log"; [ $1 = norecord ] && ok "says the recording is at fault" "grep -q RECORDING $D/run.log"
  ok "boot unit gone" "[ ! -e /etc/systemd/system/svctest-boot.service ]"; ok "install failed ($r) and went back" "[ $r != 0 ] && now $O"; ok "backstop gone" "! systemctl is-active -q svctest-backstop.timer";;
backstop) ok "installed" "[ $r = 0 ] && now $N"; sleep 290; ok "backstop put the old build back" "now $O";;
crash|reboot) ok "installed" "[ $r = 0 ] && now $N && systemctl is-enabled -q svctest-boot"; $D/keep.sh
  if [ $1 = crash ]; then sleep 6; systemctl stop aqualinkd; sleep 100; ok "down for a minute: old build back" "now $O"
  else systemctl stop svctest-deadline.timer svctest-watch svctest-web; systemctl restart aqualinkd; systemctl start svctest-boot; ok "next boot: old build back" "now $O"; fi
  ok "boot unit gone" "[ ! -e /etc/systemd/system/svctest-boot.service ] && ! systemctl is-enabled -q svctest-boot 2>/dev/null";;
*) ok "installed" "[ $r = 0 ] && now $N"; $D/keep.sh; $D/keep.sh; ok "kept, twice" "systemctl is-active -q svctest-watch && systemctl is-active -q svctest-deadline.timer && ! systemctl is-active -q svctest-backstop.timer"
  sleep 4; ok "live page" "curl -s http://127.0.0.1:8099/live.txt | grep mode=auto"
  [ $1 = deadline ] || { echo auto > /tmp/mode; }
  echo service > /tmp/mode; sleep 40; ok "counts while recording" "grep -E 'packets=[1-9].*asked=[1-9].*SERVICE=[1-9]' $D/out/live.txt"
  if [ $1 = deadline ]; then echo auto > /tmp/mode; sleep 120; ok "deadline put the old build back" "now $O"; ok "half recording kept" "grep -q SERVICE $D/out/visit-1.txt"
  else echo auto > /tmp/mode; sleep 55; ok "one mode only: still waiting" "now $N && grep -q SERVICE $D/out/visit-1.txt"
    echo timeout > /tmp/mode; sleep 30; echo auto > /tmp/mode; sleep 3; echo timeout > /tmp/mode; sleep 20; echo auto > /tmp/mode; sleep 95; ok "both seen: old build back" "now $O"; ok "timeout recorded" "grep -q TIMEOUT $D/out/visit-2.txt"
    ok "counts on the page" "grep -q asked= $D/run.log || grep -q ready=yes $D/out/live.txt"; ok "boot unit gone" "[ ! -e /etc/systemd/system/svctest-boot.service ]"; ok "deadline off" "! systemctl is-active -q svctest-deadline.timer"; $D/rollback.sh hand; ok "rollback twice" "now $O"; fi;;
esac
ok "no conf value on the page" "! grep -rq SECRET $D/out"; echo ---; cat $D/run.log | grep -v 'ws: sent'; cat $D/out/live.txt
