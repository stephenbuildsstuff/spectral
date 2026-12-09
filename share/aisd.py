#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""aisd: the Ships tool's other half. Reads the NMEA lines (!AIVDM) a decoder writes on its standard output (digi-radio
runs `AIS-catcher ... -o 1 | aisd.py DIR`), keeps the vessels heard (aislib.Ships) and writes DIR/ships.json once a
second for the radio page, as readsb writes aircraft.json. Receive only; nothing leaves the kit.
Tests: `aisd.py DIR --replay FILE [--speed X]` reads made-up NMEA from a file (lines may start with a time in seconds
and a tab); it writes the file a last time after the last line and stops."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import aislib  # noqa: E402


def write(path, doc):
    with open(path + '.tmp', 'w') as f:
        json.dump(doc, f, separators=(',', ':'))
    os.replace(path + '.tmp', path)


def lines_from(args):
    if '--replay' in args:
        name = args[args.index('--replay') + 1]
        speed = float(args[args.index('--speed') + 1]) if '--speed' in args else 1.0
        t0, w0 = None, time.time()
        for raw in open(name, encoding='ascii', errors='replace'):
            t, _, line = raw.rstrip('\n').partition('\t') if '\t' in raw else ('', '', raw.rstrip('\n'))
            if t:
                t = float(t)
                t0 = t if t0 is None else t0
                wait = w0 + (t - t0) / speed - time.time()
                if wait > 0:
                    time.sleep(wait)
            yield line
        return
    for line in sys.stdin:
        yield line


def main():
    if len(sys.argv) < 2:
        print(__doc__.strip())
        return 2
    import queue
    import threading
    d, args = sys.argv[1], sys.argv[2:]
    path = os.path.join(d, 'ships.json')
    asm, ships = aislib.Assembler(), aislib.Ships()
    write(path, dict(ships.snapshot(), state='listening'))
    q = queue.Queue(maxsize=20000)

    def reader():
        for line in lines_from(args):
            q.put(line)
        q.put(None)
    threading.Thread(target=reader, daemon=True).start()
    last, ended = 0.0, False
    while not ended:                              # the file is written every second, heard or not
        try:
            line = q.get(timeout=1.0)
            if line is None:
                ended = True
            else:
                m = asm.line(line)
                if m is not None:
                    ships.add(m)
        except queue.Empty:
            pass
        now = time.time()
        if now - last >= 1.0:
            write(path, dict(ships.snapshot(now), state='listening', bad=asm.bad))
            last = now
    write(path, dict(ships.snapshot(), state='stopped', bad=asm.bad))
    return 0


if __name__ == '__main__':
    sys.exit(main())
