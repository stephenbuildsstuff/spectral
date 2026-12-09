#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Everything behind the DMR channel, in one go (cloud workspace). About twelve minutes: three of the runs
# start the real OP25 many times over. Exits 1 if any part fails.
R=$REPO; cd $R; rc=0
one() { local name="$1"; shift; local out; out=$("$@" 2>&1); local code=$?; local last; last=$(echo "$out" | grep -E "checks,|ALL PASS|faults,|CASES BEHAVED|MISBEHAVED|SOMETHING FAILED" | tail -1)
  printf '%-58s %s\n' "$name" "$([ $code = 0 ] && echo "ok   " || echo "FAIL ")$last"; [ $code = 0 ] || { rc=1; echo "$out" | grep -E "^FAIL|SURVIVED|NOT APPLIED|Traceback" | head -8; }; }
one "the gate (dmrgate.py)"                          python3 test/dmr/test_dmrgate.py
one "the adapter (tk_digidmr.py), with a stand-in"   python3 test/dmr/test_tk_digidmr.py
one "deliberate faults in both: are they caught"     python3 test/dmr/mutate.py
one "the hub's reader, the list, OP25's config"      python3 test/dmr/test_dv_kit.py
one "the P25 talkgroup tally"                        python3 test/police/test_p25_tally.py
one "the real OP25, fed symbols"                     python3 test/dmr/run_op25.py make
one "the real OP25, through its demodulator"         python3 test/dmr/run_op25_rf.py
bash test/dmr/setup_dv.sh >/dev/null 2>&1
one "the kit's page, the real OP25 behind it"        python3 test/dmr/pagetest_dv.py
bash test/rx/setup.sh >/dev/null 2>&1
one "the Index page (regression)"                    python3 test/index/pagetest_index397.py
bash test/rx/setup.sh >/dev/null 2>&1; sleep 2
one "the receiver page (regression)"                 python3 test/rx/pagetest_rx.py
exit $rc
