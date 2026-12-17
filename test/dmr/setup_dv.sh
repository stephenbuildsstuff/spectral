#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Off the kit. The made-up kit, with the REAL OP25 (the rig's build, at the kit's commit) behind the
# Police screen's DMR channel: digi-radio dv starts it exactly as on the kit, except that the "radio" is a file
# of DMR symbols made by OP25's own generator (DIGI_DV_REPLAY) - nothing is received and nothing is sent.
# The file it plays is whatever /tmp/dv-test/replay.sym points at; pagetest_dv.py re-points it between runs.
set -e
R=$REPO
RIG="${RIG:?set RIG to an OP25 build, as for test/dmr/run_op25.py (see test/README.md)}"
W=$RIG/work
bash $R/test/rx/setup.sh >/dev/null
install -d /usr/local/share/digi-radio/dv
install -m 644 $R/share/dv/dmrgate.py $R/share/dv/tk_digidmr.py /usr/local/share/digi-radio/dv/
for c in clear_enc enc_clear both_clear both_enc; do [ -s $W/$c.sym ] || { echo "no $W/$c.sym: run test/dmr/run_op25.py make first"; exit 1; }; done
mkdir -p /tmp/dv-test && chmod 755 /tmp/dv-test
for c in clear_enc enc_clear both_clear both_enc; do
  : > /tmp/dv-test/$c.long.sym
  for i in 1 2 3 4 5 6 7 8 9 10; do cat $W/$c.sym >> /tmp/dv-test/$c.long.sym; done      # two minutes of each
done
ln -sfn /tmp/dv-test/both_clear.long.sym /tmp/dv-test/replay.sym
chmod 644 /tmp/dv-test/*.sym
pkill -u kali -f "digi-radio _serve" 2>/dev/null || true
pkill -u kali -f "multi_rx.py" 2>/dev/null || true
sleep 1
sed "s|DIGI_NETSCAN_TEST_VETH=1|DIGI_NETSCAN_TEST_VETH=1 DIGI_OP25_APPS=$RIG/src/op25/gr-op25_repeater/apps DIGI_OP25_PY=$RIG/py DIGI_DV_REPLAY=/tmp/dv-test/replay.sym|" /tmp/spectral-rx-inkit.sh > /tmp/spectral-dv-inkit.sh
grep -q DIGI_DV_REPLAY /tmp/spectral-dv-inkit.sh || { echo "could not add the rig to the made-up kit's environment"; exit 1; }
chmod 755 /tmp/spectral-dv-inkit.sh
rm -f /run/user/30033/digi-radio/mode.json /run/user/30033/digi-radio/dv.json /run/user/30033/digi-radio/dv.want
(/tmp/spectral-dv-inkit.sh /usr/local/bin/digi-radio _serve > /tmp/spectral-rx-serve.log 2>&1 &)
for i in $(seq 1 30); do curl -s -o /dev/null --noproxy 127.0.0.1 http://127.0.0.1:8090/api/meta && break; sleep 0.3; done
curl -s --noproxy 127.0.0.1 http://127.0.0.1:8090/api/meta | python3 -c "import json,sys; m=json.load(sys.stdin); print('made-up kit up, page version', m['version'])"
ls /usr/local/share/digi-radio/dv/
