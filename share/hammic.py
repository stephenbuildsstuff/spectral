# SPDX-License-Identifier: GPL-3.0-or-later
"""hammic: the kit's microphone as blocks of audio for the HAM transmit key (txstream).

The transmit engine takes a `mic` function returning the next block of audio. This provides it: a capture process
(PipeWire's pw-record, or arecord) reads the USB microphone - a DJI MIC MINI, or whatever is the default input -
as 48 kHz mono 16-bit, and read() hands back one block as floats. The read BLOCKS until the microphone has that
much audio, which paces the live transmission to real time without any clock of its own.

Nothing here opens a radio or transmits; it only reads the kit's own microphone, and only while the key is held
(the hub starts it on key-down and stops it on key-up). The capture command is overridable (DIGI_HAM_MIC), and the
tests pass their own command that emits a known tone, so this is exercised without a real microphone.
"""
import os
import shlex
import subprocess

RATE = 48000
CH = 1


def default_cmd(rate=RATE):
    """How to capture the default microphone as raw 16-bit mono at `rate`. pw-record matches the receiver's
    pw-cat (PipeWire); if it is not there, arecord off the default device. DIGI_HAM_MIC overrides the whole thing."""
    env = os.environ.get('DIGI_HAM_MIC')
    if env:
        return shlex.split(env)
    from shutil import which
    if which('pw-record'):
        return ['pw-record', '--rate', str(rate), '--channels', str(CH), '--format', 's16', '--raw',
                '--latency', '100ms', '-']
    return ['arecord', '-q', '-t', 'raw', '-f', 'S16_LE', '-r', str(rate), '-c', str(CH), '-']


class MicReader:
    """A microphone as blocks of audio. start() opens the capture, read(n) returns n float samples (or None when
    the microphone has stopped), stop() closes it. Robust to the microphone not being there - read() returns None
    and the caller sends silence."""

    def __init__(self, cmd=None, rate=RATE):
        self.cmd = cmd or default_cmd(rate)
        self.rate = rate
        self.proc = None
        self.err = ''

    def start(self):
        try:
            self.proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         bufsize=0)
        except OSError as exc:
            self.proc, self.err = None, str(exc)[:80]
        return self.proc is not None

    def read(self, n):
        """n audio samples as a float array (-1..1), or None when the microphone has ended. Blocks for the audio."""
        if self.proc is None or self.proc.stdout is None:
            return None
        import numpy as np
        want = int(n) * 2                                 # 16-bit mono
        buf = b''
        while len(buf) < want:
            chunk = self.proc.stdout.read(want - len(buf))
            if not chunk:                                 # the capture ended: hand back what there is, in whole samples
                buf = buf[:len(buf) & ~1]                 # (an odd last byte made frombuffer raise)
                return _f32(buf, np) if buf else None
            buf += chunk
        return _f32(buf, np)

    def block_reader(self, block):
        """A zero-argument function returning one `block` of samples - what txstream.Stream wants for `mic`."""
        return lambda: self.read(block)

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                try:
                    self.proc.wait(2)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
            except Exception:
                pass
            self.proc = None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None


def _f32(raw, np):
    return (np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768.0)
