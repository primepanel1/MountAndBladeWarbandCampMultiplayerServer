#!/bin/bash
# Starts database, cache, panel and wings. setup.sh calls it; a trial without
# root can call it with podman and other folders and ports.
set -euo pipefail
D=${WOR_D:-docker} KOK=${WOR_KOK:-/srv/wor-panel} IP=$WOR_IP PP=${WOR_PANEL_PORT:-80} WP=${WOR_WINGS_PORT:-8080} SOCK=${WOR_SOCK:-/var/run/docker.sock}
N=${WOR_NET:-10.213} # a trial copy beside the real one needs another range
TZN=${WOR_TZ:-$(timedatectl show -p Timezone --value 2>/dev/null || echo UTC)}
HERE=$(cd "$(dirname "$0")" && pwd); URL=http://$IP; [ "$PP" = 80 ] || URL=$URL:$PP
mkdir -p $KOK/{db,var,nginx,log,certs,etc} $KOK/wings/{volumes,archives,backups,tmp,log}
new() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }
[ -f $KOK/env ] || ( umask 077; { echo "DB_PASSWORD=$(new)"; echo "DB_ROOT=$(new)"; } > $KOK/env )
. $KOK/env
( umask 077; printf 'MYSQL_DATABASE=panel\nMYSQL_USER=pterodactyl\nMYSQL_PASSWORD=%s\nMYSQL_ROOT_PASSWORD=%s\n' $DB_PASSWORD $DB_ROOT > $KOK/db.env
cat > $KOK/panel.env <<X
APP_URL=$URL
APP_TIMEZONE=$TZN
APP_SERVICE_AUTHOR=wor@example.invalid
APP_ENV=production
LOG_CHANNEL=${WOR_LOG_CHANNEL:-stderr}
APP_ENVIRONMENT_ONLY=false
APP_API_CLIENT_RATELIMIT=3000
DB_HOST=wor-db
DB_PORT=3306
DB_PASSWORD=$DB_PASSWORD
CACHE_DRIVER=redis
SESSION_DRIVER=redis
QUEUE_DRIVER=redis
REDIS_HOST=wor-cache
MAIL_DRIVER=log
MAIL_FROM=wor@example.invalid
RECAPTCHA_ENABLED=false
PTERODACTYL_TELEMETRY_ENABLED=false
X
)
$D network inspect wor_panel >/dev/null 2>&1 || $D network create --subnet $N.2.0/24 wor_panel >/dev/null
# one address for each server, a /24 would be full at 253
$D network inspect pterodactyl_nw >/dev/null 2>&1 || $D network create --subnet $N.32.0/20 --gateway $N.32.1 pterodactyl_nw >/dev/null
# the plain panel, or the same version with Blueprint, which the petocharts add-on needs
CHARTS=0; [ ! -f $HERE/petocharts/conf.yml ] || CHARTS=1
PANEL=ghcr.io/pterodactyl/panel:v1.15.3; [ $CHARTS = 0 ] || PANEL=ghcr.io/blueprintframework/blueprint:v1.15.3
$D image inspect $PANEL >/dev/null 2>&1 || $D pull -q $PANEL
$D stop -t 30 wor-db >/dev/null 2>&1 || true
for c in wor-wings wor-panel wor-cache wor-db; do $D rm -f -v $c >/dev/null 2>&1 || true; done
R="--restart unless-stopped --network wor_panel --label wor-panel=1"
$D run -d --name wor-db $R --ip $N.2.10 --env-file $KOK/db.env -v $KOK/db:/var/lib/mysql docker.io/library/mariadb:11.4 >/dev/null
$D run -d --name wor-cache $R --ip $N.2.11 docker.io/library/redis:7-alpine >/dev/null
$D run -d --name wor-panel $R --ip $N.2.12 --add-host wor-db:$N.2.10 --add-host wor-cache:$N.2.11 -p 0.0.0.0:$PP:80 --env-file $KOK/panel.env -v $KOK/var:/app/var -v $KOK/nginx:/etc/nginx/http.d \
  -v $KOK/log:/app/storage/logs -v $KOK/certs:/etc/letsencrypt -v $HERE/fill.php:/wor/fill.php:ro \
  -v $HERE/places.json:/wor/places.json:ro -v $HERE/egg-wor-battle.json:/wor/egg-wor-battle.json:ro -v $HERE/egg-wor-location.json:/wor/egg-wor-location.json:ro $PANEL >/dev/null
echo "waiting for the panel"
for i in $(seq 180); do [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:$PP/auth/login)" = 200 ] && break; [ $i != 180 ] || { $D logs --tail 40 wor-panel; exit 1; }; sleep 1; done
if [ $CHARTS = 1 ]; then
  echo "installing the petocharts add-on, about a minute"
  $D cp $HERE/petocharts wor-panel:/blueprint_extensions/petocharts
  $D exec wor-panel sh -c 'cd /blueprint_extensions/petocharts && zip -qr /app/petocharts.blueprint . && chown -R nginx: /blueprint_extensions && cd /app && timeout 600 blueprint -install petocharts </dev/null' > $KOK/petocharts.log 2>&1 || true
  if $D exec wor-panel test -e /app/routes/blueprint/web/petocharts.php; then
    # a sample every five minutes, so the charts have no holes
    $D exec wor-panel sh -c 'mkdir -p /app/var/petocharts && chown -R nginx: /app/var && echo "*/5 * * * * PTERODACTYL_PATH=/app /usr/local/bin/php /blueprint_extensions/petocharts/cron.php >/dev/null 2>&1" > /var/spool/cron/crontabs/nginx && echo nginx >> /var/spool/cron/crontabs/cron.update'
    echo "petocharts is in"
  else echo "petocharts did not install, the panel works without it; see $KOK/petocharts.log"; tail -c 600 $KOK/petocharts.log; fi
fi
( umask 077; $D exec -e WOR_PORTS=${WOR_PORTS:-} -e WOR_RAM_MB=$(free -m | awk 'NR==2{print $2}') -e WOR_DISK_MB=$(df -BM --output=size $KOK | tail -1 | tr -dc 0-9) -e WOR_IP=$IP -e WOR_WP=$WP -e WOR_KOK=$KOK -e WOR_NET=$N -e WOR_TZ=$TZN wor-panel php /wor/fill.php node > $KOK/etc/config.yml )
$D run -d --name wor-wings $R --ip $N.2.13 -p 0.0.0.0:$WP:$WP -e TZ=$TZN -e WINGS_UID=988 -e WINGS_GID=988 -e WINGS_USERNAME=pterodactyl \
  -v $SOCK:/var/run/docker.sock -v $KOK/etc:/etc/pterodactyl -v $KOK/wings:$KOK/wings ghcr.io/pterodactyl/wings:v1.13.6 >/dev/null
echo "panel: $URL"
