#!/bin/bash
# WOR_KIND battle|location, WOR_MAP, WOR_PASS (empty: a new one every start),
# WOR_FPS, WOR_SLEEP (seconds without a player until it sleeps, 0: never),
# SERVER_PORT. The big game files stay in the image, only what the
# server writes lies in /home/container/game.
set -eu
KIND=${WOR_KIND:-location} PORT=${SERVER_PORT:-7250} FPS=${WOR_FPS:-60} PASS=${WOR_PASS:-} SLEEP=${WOR_SLEEP:-60}
case "$KIND" in battle) MODULE=LitdumBattle MAP=${WOR_MAP:-random_multi_plain_medium};;
  location) MODULE=LocationMP MAP=${WOR_MAP:-town_6_castle};; *) echo "bad WOR_KIND"; exit 1;; esac
B=/home/container/battle ROUND=
# the controller's battle: its map and password go before the panel's
if [ $KIND = battle ] && [ -f $B/campaign_state.txt ]; then
  M=$(tr -d '\r' < $B/campaign_state.txt | sed -n 's/^map=//p' | head -1); MAP=${M:-$MAP}; SLEEP=0
  [ ! -f $B/pass.txt ] || { read -r PASS; read -r ROUND; } < $B/pass.txt
fi
[[ $MAP =~ ^[A-Za-z0-9_]{1,64}$ && $PORT =~ ^[0-9]{4,5}$ && $FPS =~ ^[0-9]{2,3}$ && $PASS =~ ^[A-Za-z0-9]{0,32}$ && $SLEEP =~ ^[0-9]{1,5}$ ]] || { echo "bad setting"; exit 1; }
SRC=/opt/wor/$KIND H=/home/container G=/home/container/game
new() { od -An -N8 -tx1 /dev/urandom | tr -d ' \n'; }
mkdir -p $H/logs
[ ! -f $G/dedicated_rgl_log.txt ] || cp $G/dedicated_rgl_log.txt "$H/logs/$(date +%Y%m%d_%H%M%S).txt"
ls -1t $H/logs | tail -n +11 | while read -r f; do rm -f "$H/logs/$f"; done
rm -rf $G; mkdir -p $G/Modules/$MODULE
for f in $SRC/*; do case "$f" in */Modules) ;; *.txt|*.ini) cp "$f" $G/;; *) ln -s "$f" $G/;; esac; done
for f in $SRC/Modules/$MODULE/*; do case "$f" in */lua) cp -r "$f" $G/Modules/$MODULE/;; *) ln -s "$f" $G/Modules/$MODULE/;; esac; done
chmod -R u+w $G/Modules/$MODULE/lua
L=$G/Modules/$MODULE/lua; : > $L/poc_status.txt; cd $G
sed -i "s/^iMaxFrameRate=.*/iMaxFrameRate=$FPS/" server_config.ini
{ echo "set_pass_admin $(new)"; echo "set_pass ${PASS:-$(new)}"
  tr -d '\r' < $([ $KIND = battle ] && echo LitdumBattle.txt || echo LocationMP.txt) | grep -vE '^set_pass(_admin)? ' \
   | sed -E "s/^(set_map|add_map) .*/\1 $MAP/; s/^set_port .*/set_port $PORT/"; } > server.txt
if [ $KIND = battle ]; then
  # what the controller wrote for this battle, else an example
  S=$B/campaign_state.txt; [ -f $S ] || S=/opt/wor/battle_state.txt
  tr -d '\r' < $S | sed "s/^map=.*/map=$MAP/" > $L/campaign_state.txt; echo 0 > $L/team.txt; echo 1 > $L/reload_battle.txt
else
  # which place this is, for the spawn points (from the project's location registry)
  grep -m1 "^$MAP|" /opt/wor/places.txt | { IFS='|' read -r mp id kind spawn || true
    printf 'mp_scene=%s\nspawn_profile=%s\ninstance_key=%s:1\nlocation_id=%s\nlocation_kind=%s\n' "$MAP" "${spawn:-default}" "$MAP" "${id:-$MAP}" "${kind:-other}"; } > $L/active_location.txt
fi
# Wine's own 590 MB stay in the image too
W=$H/.wine; rm -rf $W; mkdir -p $W/drive_c; cp /opt/wineprefix/*.reg /opt/wineprefix/.update-timestamp $W/; cp -a /opt/wineprefix/dosdevices $W/
for f in /opt/wineprefix/drive_c/*; do case "$f" in */users) cp -a "$f" $W/drive_c/;; *) ln -s "$f" $W/drive_c/;; esac; done
export WINEPREFIX=$W; unset DISPLAY
: > dedicated_rgl_log.txt
tail ---disable-inotify -q -n +1 -F dedicated_rgl_log.txt $L/poc_status.txt 2>/dev/null | grep --line-buffered -vE 'skeleton animation|Unable to map|: file truncated' &
echo "WoR $KIND server, map $MAP, UDP $PORT"
# its own console repeats every line it reads, the passwords too: only the real log is shown
wine mb_warband_wse2_dedicated.exe --config-path server_config.ini -r server.txt --module $MODULE >/dev/null 2>&1 &
W=$!; [ $SLEEP = 0 ] || wor_sleep $PORT $SLEEP &
# the controller looks for this: open, for its battle
[ -z "$ROUND" ] || { until grep -qi ":$(printf %04X $PORT) " /proc/net/udp; do sleep 0.2; done; echo "$ROUND" > $G/ready.txt; } &
trap 'echo "stopping"; pkill -CONT -f "mb_warband|conhost"; wineserver -k; wait $W; exit 0' INT TERM
wait $W; R=$?; echo "the server ended ($R)"; exit $R
