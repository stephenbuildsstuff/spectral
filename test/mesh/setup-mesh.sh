#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Off the kit: the made-up kit's mesh: a stand-in digi-mesh (sudo for kali), two simulated meshtasticd nodes
# (A for the kit, B for "bob"), and bob's two engines (MeshCore over a made-up air to the kit's engine, Meshtastic on
# node B, bridged to node A). The kit's own engines are started by its page server (setup.sh first).
T=/tmp/digi-test
pkill -f 'bin/python[0-9.]* [^ ]*meshd[.]py (meshcore|meshtastic)' 2>/dev/null; for i in $(seq 1 30); do pgrep -f 'bin/python[0-9.]* [^ ]*meshd[.]py (meshcore|meshtastic)' >/dev/null || break; sleep 0.5; done; pkill -f 'meshtasticd -s' 2>/dev/null; sleep 1
rm -rf $T; mkdir -p $T/nA $T/nB $T/bob/run && chmod 755 $T
install -m 755 $REPO/test/mesh/stub-digi-mesh /usr/local/sbin/digi-mesh
echo 'kali ALL=(root) NOPASSWD: /usr/local/sbin/digi-mesh' > /etc/sudoers.d/digi-test && chmod 440 /etc/sudoers.d/digi-test
rm -rf /home/kali/.local/state/meshcore-uconsole /home/kali/.local/share/meshcore-uconsole /home/kali/.local/state/digi-mesh
rm -f /run/user/30033/digi-radio/mesh-*
(LD_LIBRARY_PATH=/opt/digi-test/mtd/libs/usr/lib/x86_64-linux-gnu setsid /opt/digi-test/mtd/root/usr/bin/meshtasticd -s \
   -c /opt/digi-test/mtd/sim/config.yaml -d $T/nB -h 02:00:00:00:00:0b -p 4432 > $T/nB.log 2>&1 & echo $! > $T/mtB.pid)
sleep 3
B="env -i HOME=$T/bob XDG_RUNTIME_DIR=$T/bob/run PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1"
($B DIGI_MESH_MC_FAKEAIR=47402:47401 setsid /opt/digi-test/mcvenv/bin/python $REPO/share/meshd.py meshcore > $T/bob-mc.log 2>&1 &)
($B DIGI_MESH_MT_PORT=4432 DIGI_MESH_MT_SERVICE= DIGI_MESH_MT_SIMBRIDGE=47502:47501 setsid /opt/digi-test/mtvenv/bin/python $REPO/share/meshd.py meshtastic > $T/bob-mt.log 2>&1 &)
sleep 4
ls $T/bob/run/digi-radio/
