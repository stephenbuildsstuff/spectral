# SPDX-License-Identifier: GPL-3.0-or-later
"""hammic off the kit: the microphone reader, driven by a stand-in capture command that emits a known tone instead
of a real USB microphone. It must read blocks back as floats, pace to real time by blocking, end cleanly at EOF,
and survive the microphone not being there at all.

Run: python3 test_hammic.py
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os
import sys

import numpy as np

SHARE = os.environ.get('DIGI_SHARE', (REPO + '/share'))
sys.path.insert(0, SHARE)
import hammic as H  # noqa: E402

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


# a stand-in capture: 48000 samples (one second) of a 1 kHz tone, s16le mono, then EOF
EMIT = [sys.executable, '-c',
        'import sys,math,array;sr=48000;n=48000;'
        'a=array.array("h",[int(30000*math.sin(2*math.pi*1000*i/sr)) for i in range(n)]);'
        'sys.stdout.buffer.write(a.tobytes())']

# ---- default_cmd -----------------------------------------------------------------------------------------
os.environ['DIGI_HAM_MIC'] = 'arecord -D plughw:3 -f S16_LE -r 48000 -c 1 -t raw -'
cmd = H.default_cmd()
check('DIGI_HAM_MIC overrides the capture command, split into words',
      cmd[0] == 'arecord' and 'plughw:3' in cmd and '-' == cmd[-1], cmd)
del os.environ['DIGI_HAM_MIC']
cmd = H.default_cmd()
check('with no override it is pw-record (PipeWire) or arecord', cmd[0] in ('pw-record', 'arecord'), cmd[0])
check('...asking for 48 kHz mono raw', ('48000' in cmd) and (cmd.count('1') >= 1), cmd)

# ---- reading blocks back ---------------------------------------------------------------------------------
m = H.MicReader(cmd=EMIT)
check('a reader is not alive before it is started', not m.alive())
started = m.start()
check('start() opens the capture', started and m.alive())
blk = m.read(4800)                                        # one block = a tenth of a second at 48 kHz
check('read(n) returns n float samples', blk is not None and len(blk) == 4800, None if blk is None else len(blk))
check('...as floats in -1..1', blk is not None and blk.dtype == np.float32 and float(np.max(np.abs(blk))) <= 1.0,
      None if blk is None else float(np.max(np.abs(blk))))
# the dominant frequency of the recovered block is 1 kHz: the bytes were read back as the right samples
sp = np.abs(np.fft.rfft(blk * np.hanning(len(blk))))
frq = np.fft.rfftfreq(len(blk), 1 / 48000)
check('...and it is the 1 kHz tone that was captured', abs(frq[np.argmax(sp)] - 1000) < 30, '%.0f Hz' % frq[np.argmax(sp)])

# read the rest; after the one second of audio the capture ends and read() returns None
got = 4800
for _ in range(20):
    b = m.read(4800)
    if b is None:
        break
    got += len(b)
check('it reads the whole second, then read() returns None at EOF', got == 48000 and b is None, got)
m.stop()
check('stop() is safe and leaves it not alive', not m.alive())

# ---- block_reader ---------------------------------------------------------------------------------------
m2 = H.MicReader(cmd=EMIT)
m2.start()
fn = m2.block_reader(4800)
check('block_reader(block) gives a zero-argument function returning one block', callable(fn) and len(fn()) == 4800)
m2.stop()

# ---- the microphone is not there -----------------------------------------------------------------------
m3 = H.MicReader(cmd=['this-command-does-not-exist-xyz', '--nope'])
check('a missing capture command fails to start, it does not raise', m3.start() is False and m3.err)
check('...and read() just returns None (the caller sends silence)', m3.read(4800) is None)
m3.stop()

print('\n' + ('ALL PASS' if ok else 'SOME FAILED'))
sys.exit(0 if ok else 1)
