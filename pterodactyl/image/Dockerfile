# Warband (WSE2) battle and town server under Wine, for Pterodactyl's Wings.
# Holds game files: a local image, never push it anywhere.
FROM docker.io/library/debian:12-slim AS sleep
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev
COPY wor_sleep.c /
RUN gcc -O2 -Wall -static -o /wor_sleep /wor_sleep.c

FROM docker.io/library/debian:12-slim
RUN dpkg --add-architecture i386 && apt-get update \
 && apt-get install -y --no-install-recommends wine wine32:i386 xvfb xauth tini procps ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd -g 988 container && useradd -u 988 -g 988 -d /home/container container \
 && mkdir -p /home/container /opt/wineprefix && chown 988:988 /home/container /opt/wineprefix
USER container
ENV WINEDEBUG=-all WINEARCH=win32 WINEDLLOVERRIDES="mscoree,mshtml="
RUN WINEPREFIX=/opt/wineprefix xvfb-run -a sh -c 'wineboot -i && wineserver -w' && rm -rf /tmp/.X* /tmp/wine*
# no screen: Wine's empty graphics driver
RUN printf '%s\n' '' '[Software\\Wine\\Drivers]' '"Graphics"="null"' >> /opt/wineprefix/user.reg
USER root
RUN chmod -R a+rX /opt/wineprefix
COPY location /opt/wor/location
COPY battle /opt/wor/battle
COPY places.txt /opt/wor/places.txt
COPY --from=sleep /wor_sleep /usr/local/bin/wor_sleep
COPY example_battle.txt /opt/wor/battle_state.txt
COPY start.sh /start.sh
USER container
ENV HOME=/home/container
WORKDIR /home/container
ENTRYPOINT ["tini", "-g", "--", "bash", "/start.sh"]
