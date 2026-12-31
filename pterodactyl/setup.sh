#!/bin/bash
# sudo bash setup.sh : Docker, Pterodactyl panel + Wings, 6 battle servers and
# one server for every place of the game. For a machine in the local network.
# Run it again after send.py brought something new, or the machine got a new
# address: it changes only what differs. remove.sh takes all away.
set -euo pipefail
[ $EUID = 0 ] || { echo "run it with sudo"; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd); KOK=/srv/wor-panel; export WOR_NET=${WOR_NET:-10.213}
[ -d $HERE/image/battle ] && [ -f $HERE/places.json ] || { echo "the game files are missing: run send.py first"; exit 1; }
IF=$(ip -4 r show default | awk '{print $5; exit}'); IP=$(ip -4 -o a show dev $IF | awk '{print $4; exit}'); IP=${IP%/*}
LAN=$(ip -4 r show dev $IF scope link proto kernel | awk '{print $1; exit}')
echo "address $IP, only $LAN may open the panel"
mkdir -p $KOK; chmod 711 $KOK
if [ ! -f $KOK/eklenen ]; then
  if ss -ltnH | awk '{print $4}' | grep -qE ':(80|8080)$'; then echo "port 80 or 8080 is in use, nothing was changed"; rmdir $KOK; exit 1; fi
  sysctl -n net.ipv4.ip_forward > $KOK/ip_forward
  command -v docker >/dev/null && touch $KOK/docker_vardi
  dpkg-query -W -f '${Package}\n' | sort > $KOK/once; : > $KOK/eklenen
fi
if ! command -v docker >/dev/null; then
  mkdir -p /etc/docker
  # Docker's own default ranges could take the one of the local network
  [ -f /etc/docker/daemon.json ] || { echo "{\"bip\":\"$WOR_NET.0.1/24\",\"default-address-pools\":[{\"base\":\"$WOR_NET.16.0/20\",\"size\":24}]}" > /etc/docker/daemon.json; touch $KOK/daemon_json; }
  apt-get update -q; DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends docker.io curl
  dpkg-query -W -f '${Package}\n' | sort | comm -13 $KOK/once - > $KOK/eklenen
fi
cat > $KOK/lan_only.sh <<W
#!/bin/bash
# the panel and wings answer only to the local network
iptables -t raw -N WOR_PANEL 2>/dev/null || iptables -t raw -F WOR_PANEL
iptables -t raw -C PREROUTING -j WOR_PANEL 2>/dev/null || iptables -t raw -I PREROUTING -j WOR_PANEL
iptables -t raw -A WOR_PANEL -i $IF -p tcp -m multiport --dports 80,8080 ! -s $LAN -j DROP
W
cat > /etc/systemd/system/wor-panel-duvar.service <<W
[Unit]
Description=WoR panel: local network only
Before=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/bash $KOK/lan_only.sh
[Install]
WantedBy=multi-user.target
W
systemctl daemon-reload; systemctl enable -q wor-panel-duvar; systemctl restart wor-panel-duvar; systemctl enable -q --now docker
echo "building the image of the game servers, a few minutes the first time"
old=$(docker image inspect wor-game:1 --format '{{.Id}}' 2>/dev/null || true)
docker build -q -t wor-game:1 $HERE/image >/dev/null
SIGNAL=start; [ -z "$old" ] || [ "$old" = "$(docker image inspect wor-game:1 --format '{{.Id}}')" ] || SIGNAL=restart
WOR_IP=$IP bash $HERE/stack.sh
docker exec wor-db sh -c 'mariadb -N -upterodactyl -p"$MYSQL_PASSWORD" panel -e "select count(*) from users"' > $KOK/n
[ "$(cat $KOK/n)" != 0 ] || bash $HERE/admin.sh
for i in $(seq 30); do curl -s -o /dev/null http://127.0.0.1:8080 && break; sleep 1; done
for i in 1 2 3 4 5; do docker exec -e WOR_PLACES="${WOR_PLACES:-}" -e WOR_BATTLES="${WOR_BATTLES:-}" wor-panel php /wor/fill.php servers $SIGNAL && break; [ $i != 5 ] || exit 1; sleep 5; done
echo; echo "DONE. Panel: http://$IP   user: admin"
