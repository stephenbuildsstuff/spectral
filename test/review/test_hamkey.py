# SPDX-License-Identifier: GPL-3.0-or-later
"""The HAM key against a stand-in radio, built the way the page server builds it (review, 9 Dec 2026).

Four faults, each of which the older tests could not see because they always handed the stream their own sender:
  1. with the defaults, nothing reached the radio ("'NoneType' object is not callable") while the page said "on air";
  2. a failure after the radio had opened left it open and every transmit tool locked out;
  3. a tone that is not a number became NaN in every sample;
  4. with the microphone read stalled, neither the dead-man nor the time-out ended the over.
Nothing here is a radio and nothing is transmitted. Run: python3 test/review/test_hamkey.py
"""
import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'share'))
sys.path.insert(0, HERE)
os.environ['DIGI_TX_AUDIT'] = os.path.join(tempfile.mkdtemp(prefix='spectral-ham-'), 'tx-audit.log')
import fake_soapy                                                                        # noqa: E402
seen = fake_soapy.install()
import numpy as np                                                                       # noqa: E402
import txlib                                                                             # noqa: E402
import txstream as T                                                                     # noqa: E402

ok = True


def check(name, cond, detail=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, '' if cond else '  <- %s' % (detail,)))


def wait(fn, secs=3.0):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


# 1. the defaults: exactly the page server's call, Stream(mic=..., on_end=...) with no sender given
ended = []
s = T.Stream(mic=None, on_end=lambda: ended.append(1))
r = s.start(146.52, mode='cw', max_ptt=180)
time.sleep(0.6)
check('with the default sender, samples reach the radio', seen['samples'] > 100000 and s.state().get('on') is True, (seen, s.state()))
s.stop('key up')
check('key-up ends it, closes the radio and frees the transmitter', wait(lambda: not txlib._busy[0]) and seen['closed'] == 1
      and (s.state().get('last') or {}).get('why') == 'key up', (seen, s.state()))
check('on_end ran exactly once', len(ended) == 1, ended)
tail = txlib.audit_tail(1)
check('the over is one line in the audit log', len(tail) == 1 and tail[0]['kind'] == 'ham:cw' and tail[0]['mhz'] == 146.52, tail)

# 2. a failure after every check has passed must leave nothing held
fake_soapy.install()
boom = T.Stream(mic=None, send=lambda iq: None, open_radio=lambda *a: 'radio', close_radio=lambda: closed.append(1))
closed = []
real_thread = T.threading.Thread


class NoThreads:
    def __init__(self, *a, **k):
        raise RuntimeError('cannot start a thread')


T.threading.Thread = NoThreads
try:
    try:
        boom.start(146.52, mode='fm')
        raised = None
    except RuntimeError as exc:
        raised = exc
finally:
    T.threading.Thread = real_thread
check('a failure after the radio opened closes it and frees the transmitter',
      raised is not None and closed == [1] and not txlib._busy[0] and not boom.on, (raised, closed, txlib._busy[0], boom.on))

# 3. tones: only a finite number of zero or more
for bad in (float('nan'), float('inf'), -1, 'abc'):
    fake_soapy.install()
    st = T.Stream(mic=None)
    try:
        st.start(146.52, mode='fm', tone=bad)
        said = None
    except T.Refused as exc:
        said = str(exc)
    check('a tone of %r is refused before the radio is opened' % (bad,), said and seen['opened'] <= 1 and not txlib._busy[0] and not st.on,
          (said, dict(seen), txlib._busy[0]))
    if st.on:
        st.stop()
        wait(lambda: not txlib._busy[0])
fake_soapy.install()
st = T.Stream(mic=None)
st.start(146.52, mode='fm', tone=100.0)
time.sleep(0.4)
st.stop()
wait(lambda: not txlib._busy[0])
check('a real tone transmits, and no block holds a NaN', seen['writes'] > 0 and seen['nan_writes'] == 0, dict(seen))

# 4. the microphone stalls: alive, silent. No heartbeat is ever sent and the time-out is 2 s.
fake_soapy.install()
stall, calls, unblocked = threading.Event(), {'n': 0}, []


def mic():
    calls['n'] += 1
    if calls['n'] > 2:
        stall.wait()                                  # what MicReader.read() does on a silent pipe
    time.sleep(0.1)
    return np.zeros(T.BLOCK)


def unblock():
    unblocked.append(time.time())
    stall.set()


st = T.Stream(mic=mic, unblock=unblock)
t0 = time.time()
st.start(146.52, mode='fm', max_ptt=2)
gone = wait(lambda: not txlib._busy[0], 6.0)
took = time.time() - t0
check('with the microphone stalled and no heartbeat, the dead-man still ends the over (in %.1f s)' % took,
      gone and took < T.DEADMAN + 1.5 and unblocked and (st.state().get('last') or {}).get('why') == 'lost the page',
      (gone, took, st.state()))
check('...and the radio was closed', seen['closed'] == 1, dict(seen))

fake_soapy.install()
stall.clear()
calls['n'] = 0
del unblocked[:]
st = T.Stream(mic=mic, unblock=unblock)
t0 = time.time()
st.start(146.52, mode='fm', max_ptt=1)
beats = threading.Event()


def beat():
    while not beats.is_set():
        st.beat()
        time.sleep(0.2)


threading.Thread(target=beat, daemon=True).start()
gone = wait(lambda: not txlib._busy[0], 6.0)
took = time.time() - t0
beats.set()
check('with the microphone stalled and the page still there, the time-out ends it (in %.1f s)' % took,
      gone and 0.9 < took < 2.6 and (st.state().get('last') or {}).get('why') == 'time-out', (gone, took, st.state()))

# the CW envelope without the per-sample loop is the envelope the loop made
def loop_env(level, target, step, n):
    out = np.empty(n)
    for i in range(n):
        level += step if level < target else -step if level > target else 0.0
        level = min(1.0, max(0.0, level))
        out[i] = level
    return out


worst = 0.0
for level, down in ((0.0, True), (1.0, False), (0.37, True), (0.37, False), (1.0, True), (0.0, False)):
    cw = T.CwMod(T.RATE)
    cw.level = level
    cw.key(down)
    n = 12000
    got = np.abs(cw.feed(n)) / cw.amp
    want = loop_env(level, 1.0 if down else 0.0, cw.step, n)
    worst = max(worst, float(np.max(np.abs(got - want))))
check('the vectorised CW envelope matches the sample-by-sample one (worst difference %.2g)' % worst, worst < 1e-6, worst)
t0 = time.perf_counter()
cw = T.CwMod(T.RATE)
cw.key(True)
for _ in range(20):
    cw.feed(100000)
ms = (time.perf_counter() - t0) / 20 * 1000
check('a 100 ms block of CW takes %.1f ms to build here (it was about 15)' % ms, ms < 8.0, ms)

# claim(): testing the flag and setting it are one step
txlib.release()
got = []
gate = threading.Barrier(16)


def grab():
    gate.wait()
    got.append(txlib.claim())


ts = [threading.Thread(target=grab) for _ in range(16)]
[t.start() for t in ts]
[t.join() for t in ts]
check('16 threads asking for the transmitter at once: exactly one gets it', got.count(True) == 1, got)
txlib.release()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
