# SPDX-License-Identifier: GPL-3.0-or-later
"""A fake rtl_tcp device, so a live-receiver feature can be tested without a receiver.

rtl_433's `-S` (keep the raw samples of each signal) writes nothing when it reads from a FILE - its own help
calls -S the mode for generating test files from a receiver. So to test the Remotes screen's sample-keeping in
the cloud, something has to look like a receiver: rtl_tcp is the simplest one rtl_433 speaks.

The protocol, as rtl_433's rtl_tcp input expects it: on connect the server sends 12 bytes - the magic "RTL0",
the tuner type and the gain count, both big-endian - and then streams unsigned 8-bit I/Q for ever. The client
sends 5-byte commands (set frequency, set rate, set gain); this server reads and ignores them, because the
samples it has are the samples it gives.
"""
import socket, struct, threading, time


class FakeRtlTcp:
    def __init__(self, samples, rate=1024000, host='127.0.0.1', port=0, loop=True, gap_secs=0.3):
        self.data = bytes(samples)
        self.rate = int(rate)
        self.loop = bool(loop)
        self.gap = float(gap_secs)
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind((host, port))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.stop = threading.Event()
        self.t = threading.Thread(target=self._serve, daemon=True)

    def url(self):
        return 'rtl_tcp://127.0.0.1:%d' % self.port

    def start(self):
        self.t.start()
        return self

    def _serve(self):
        try:
            self.srv.settimeout(30)
            c, _ = self.srv.accept()
        except OSError:
            return
        try:
            c.sendall(b'RTL0' + struct.pack('>II', 5, 29))      # magic, tuner type R820T, 29 gains
            threading.Thread(target=self._drain, args=(c,), daemon=True).start()
            quiet = bytes([128, 128]) * int(self.rate * self.gap)
            while not self.stop.is_set():
                c.sendall(self.data)
                c.sendall(quiet)
                if not self.loop:
                    break
        except OSError:
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass

    def _drain(self, c):
        """Read and ignore the client's set-frequency / set-rate commands."""
        try:
            while not self.stop.is_set():
                if not c.recv(5):
                    return
        except OSError:
            pass

    def close(self):
        self.stop.set()
        try:
            self.srv.close()
        except OSError:
            pass
