#!/bin/bash
# sudo bash remove.sh : takes away everything setup.sh added.
set -uo pipefail
[ $EUID = 0 ] || { echo "run it with sudo"; exit 1; }
KOK=/srv/wor-panel; [ -f $KOK/eklenen ] || { echo "setup.sh was never run here"; exit 1; }
echo "The panel, its users and settings and all its servers go. There is no way back."
read -rp "Type REMOVE to go on: " c; [ "$c" = REMOVE ] || { echo "nothing was changed"; exit 1; }
if command -v docker >/dev/null; then
  docker rm -f wor-wings 2>/dev/null
  ids=$(docker ps -aq --filter label=wor-panel=1; docker ps -aq --filter label=Service=Pterodactyl); [ -z "$ids" ] || docker rm -f -v $ids
  docker network rm wor_panel pterodactyl_nw
  docker rmi wor-game:1 localhost/wor-game:1 ghcr.io/pterodactyl/panel:v1.15.3 ghcr.io/blueprintframework/blueprint:v1.15.3 ghcr.io/pterodactyl/wings:v1.13.6 mariadb:11.4 redis:7-alpine debian:12-slim 2>/dev/null
fi
systemctl disable -q --now wor-panel-duvar; rm -f /etc/systemd/system/wor-panel-duvar.service; systemctl daemon-reload
iptables -t raw -D PREROUTING -j WOR_PANEL; iptables -t raw -F WOR_PANEL; iptables -t raw -X WOR_PANEL
if [ ! -f $KOK/docker_vardi ] && [ -s $KOK/eklenen ]; then
  if [ -n "$(docker ps -aq)$(docker volume ls -q)" ]; then echo "Docker stays: there are other things in it"
  else
    systemctl stop docker.socket docker containerd
    xargs -r env DEBIAN_FRONTEND=noninteractive apt-get purge -y -q < $KOK/eklenen
    rm -rf /var/lib/docker /var/lib/containerd; [ ! -f $KOK/daemon_json ] || rm -rf /etc/docker
    ip link del docker0 2>/dev/null; sysctl -qw net.ipv4.ip_forward=$(cat $KOK/ip_forward)
    echo "Docker is gone too"
  fi
fi
rm -rf $KOK; echo "DONE. Only this folder is left. Restart the machine when it suits, Docker's network rules go with that."
