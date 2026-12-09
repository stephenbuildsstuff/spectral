#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run Spectral's unit tests: every test/*/test_*.py and the mutation tests (test/*/mutate*.py), one at a time.

    python3 test/run_unit.py               all of them
    python3 test/run_unit.py rds ham       only those whose path contains "rds" or "ham"
    python3 test/run_unit.py --list        what would run

Nothing here needs a radio, the network or root, and nothing is transmitted. A test that needs something this
computer does not have (GNU Radio, direwolf, a meshtasticd built for simulation...) says SKIP and why; see
test/README.md for what each one wants. The page tests (pagetest_*.py) and hub tests are not run here: they need
the made-up kit described in test/README.md.

Each test runs in its own process group, which is ended afterwards, so a receiver or mesh engine a failed test
started does not outlive it. The output of a test that did not pass is kept, and its path is printed.
Exit status: 0 if nothing failed (skips are not failures), 1 otherwise.
"""
import argparse
import glob
import os
import signal
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = 77


def found():
    tests = glob.glob(os.path.join(REPO, 'test', '*', 'test_*.py')) + glob.glob(os.path.join(REPO, 'test', '*', 'mutate*.py'))
    return sorted(os.path.relpath(t, REPO) for t in tests)


def run(rel, timeout, logs):
    t0 = time.time()
    log = os.path.join(logs, rel.replace(os.sep, '_') + '.log')
    with open(log, 'w') as out:
        p = subprocess.Popen([sys.executable, rel], cwd=REPO, stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
        try:
            rc = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            rc = None
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)            # whatever it started and left behind
            except (ProcessLookupError, PermissionError):
                pass
            p.wait()
    text = open(log, errors='replace').read()
    lines = text.splitlines()
    fails = [ln for ln in lines if ln.startswith('FAIL') or ln.lstrip().startswith('FAIL ')]
    if rc is None:
        status, why = 'TIMEOUT', 'no result in %d s' % timeout
    elif rc == SKIP:
        status = 'SKIP'
        why = next((ln[5:] for ln in lines if ln.startswith('SKIP ')), '')
    elif rc == 0 and not fails:
        status, why = 'PASS', ''
    else:
        status = 'FAIL'
        why = (fails[0] if fails else next((ln for ln in reversed(lines) if ln.strip()), 'exit %s' % rc))[:150]
    if status in ('PASS', 'SKIP'):
        os.unlink(log)
        log = None
    return status, time.time() - t0, why, log


def main():
    ap = argparse.ArgumentParser(description='Run the unit tests one at a time.')
    ap.add_argument('only', nargs='*', help='run only tests whose path contains one of these')
    ap.add_argument('--timeout', type=int, default=900, help='seconds a test may take (default 900)')
    ap.add_argument('--list', action='store_true', help='list the tests and stop')
    a = ap.parse_args()
    tests = [t for t in found() if not a.only or any(o in t for o in a.only)]
    if a.list:
        print('\n'.join(tests))
        return 0
    logs = tempfile.mkdtemp(prefix='spectral-tests-')
    count = {'PASS': 0, 'SKIP': 0, 'FAIL': 0, 'TIMEOUT': 0}
    t0 = time.time()
    for rel in tests:
        status, secs, why, log = run(rel, a.timeout, logs)
        count[status] += 1
        print('%-7s %5.0fs  %s%s' % (status, secs, rel, ('  - ' + why) if why else ''), flush=True)
        if log:
            print('                output: %s' % log, flush=True)
    print('\n%d passed, %d skipped, %d failed, %d timed out (%d tests, %.0f s)'
          % (count['PASS'], count['SKIP'], count['FAIL'], count['TIMEOUT'], len(tests), time.time() - t0))
    if not (count['FAIL'] or count['TIMEOUT']):
        os.rmdir(logs) if not os.listdir(logs) else None
    return 1 if count['FAIL'] or count['TIMEOUT'] else 0


if __name__ == '__main__':
    sys.exit(main())
