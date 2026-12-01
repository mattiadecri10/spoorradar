#!/bin/sh
# Een Fly-volume wordt als root gekoppeld. Geef de map aan de serveraccount
# en start daarna de server zonder rootrechten.
set -e
chown spoorradar:spoorradar /data
exec setpriv --reuid=spoorradar --regid=spoorradar --init-groups "$@"
