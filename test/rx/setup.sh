#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Off the kit: install the receiver v2 files into the made-up kit and start its page server (fake receiver).
set -e
pkill -u kali -f "digi-radio _serve" 2>/dev/null || true
pkill -u kali -f "digi-listen.py" 2>/dev/null || true
sleep 1
pkill -u kali -f 'bin/python[0-9.]* [^ ]*meshd[.]py (meshcore|meshtastic)' 2>/dev/null || true; for i in $(seq 1 30); do pgrep -u kali -f 'bin/python[0-9.]* [^ ]*meshd[.]py (meshcore|meshtastic)' >/dev/null || break; sleep 0.5; done
# Every module and page, as an install puts them on a kit: a list kept here went stale more than once (radardetail.py
# was once missing from it, so page tests read an old copy).
install -d /usr/local/share/digi-radio /usr/local/share/digi-radio/phone /usr/local/share/digi-radio/dv
install -m 644 "$REPO"/share/*.py "$REPO"/share/index.html "$REPO"/share/*.json "$REPO"/share/*.gz "$REPO"/share/*.svg /usr/local/share/digi-radio/
install -m 644 "$REPO"/share/phone/* /usr/local/share/digi-radio/phone/
install -m 644 "$REPO"/share/dv/*.py /usr/local/share/digi-radio/dv/
install -m 755 $REPO/bin/digi-radio /usr/local/bin/digi-radio
# the TETRA decoder, when it has been built on this box (job 409): the made-up kit gets the same binary the
# real one gets, so the page test exercises the whole chain rather than the "no decoder here" path
[ -x /tmp/tetra-src/tetra-kit/decoder/decoder ] && install -m 755 /tmp/tetra-src/tetra-kit/decoder/decoder /usr/local/bin/tetra-decoder || true
rm -f /home/kali/.config/digi-radio/favorites.json /home/kali/.config/digi-radio/receiver.json /home/kali/.config/digi-radio/ham.json /usr/local/share/digi-radio/sat-record
rm -rf /home/kali/Recordings/Radio /home/kali/Pictures/Satellites /home/kali/.config/digi-radio/satellites.json     # the made-up kit's recordings and pictures (tests start with none)
mkdir -p /run/user/30033/digi-radio && chown -R kali:kali /run/user/30033
rm -f /run/user/30033/digi-radio/listen.json /run/user/30033/digi-radio/spectrum.json /run/user/30033/digi-radio/mode.json
# a made-up last GPS fix for the test kit (job 347: no fixed place in the app; screens that need a position use the
# GPS or its last fix). Denver, so the nationwide police list has rows; nothing to do with the real kit.
mkdir -p /home/kali/.local/state/digi-radio && printf '{"lat": 39.74, "lon": -104.99, "t": %d}' "$(date +%s)" > /home/kali/.local/state/digi-radio/last-fix.json
chown -R kali:kali /home/kali/.local/state/digi-radio
cat > /tmp/spectral-rx-inkit.sh <<W
#!/bin/bash
exec sudo -u kali env -i HOME=/home/kali USER=kali LOGNAME=kali DISPLAY=:0 XDG_RUNTIME_DIR=/run/user/30033 DIGI_AIS_TRAFFIC=$REPO/test/ais/traffic.txt DIGI_SAT_TLE=$REPO/test/sat/made.tle DIGI_SAT_TEST_PASS=\${DIGI_SAT_TEST_PASS:-} PYTHONPATH=/opt/digi-test/ephem-lib PATH=$REPO/test/sat/stubs:$REPO/test/ais/stubs:$REPO/test/police/stubs:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin DIGI_MESH_PY_MC=/opt/digi-test/mcvenv/bin/python DIGI_MESH_PY_MT=/opt/digi-test/mtvenv/bin/python DIGI_MESH_MC_FAKEAIR=47401:47402 DIGI_MESH_MT_PORT=4431 DIGI_MESH_MT_SERVICE=pidfile:/tmp/digi-test/mtA.pid DIGI_MESH_MT_SIMBRIDGE=47501:47502 DIGI_LISTEN_FAKE=1 DIGI_LISTEN_DEVS=rtl,hackrf DIGI_LISTEN_FAKE_SIG=162.55,162.475@0.3 DIGI_NETSCAN_TEST_VETH=1 "\$@"
W
chmod 755 /tmp/spectral-rx-inkit.sh
(/tmp/spectral-rx-inkit.sh /usr/local/bin/digi-radio _serve > /tmp/spectral-rx-serve.log 2>&1 &)
for i in $(seq 1 30); do curl -s -o /dev/null -H 'Host: 127.0.0.1:8090' http://127.0.0.1:8090/api/meta && break; sleep 0.3; done
curl -s -H 'Host: 127.0.0.1:8090' http://127.0.0.1:8090/api/meta | python3 -c "import json,sys; m=json.load(sys.stdin); print('meta version', m['version'], 'rx', bool(m.get('rx')))"
