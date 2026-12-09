# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 359 (off the kit; stephenbuildsstuff: "Does the radar differentiate movement in environment and it moving (gps)?" then "Please").
motion.py on a simulated room in simulated time: the GPS says when the kit itself is carried (a steady walking pace):
"kit moving", nothing counted as movement around it, a movement that began just before is taken back, and the room is
learnt again where it stops. GPS jitter, a poor fix and a lost fix. Without a fix: a person walking by stays a movement;
the kit carried (every signal settles somewhere else) is marked as the kit and the room learnt again. And the gpsd reader
on a stand-in gpsd. Run: python3 test_kitmove.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, random, socket, sys, threading, time
sys.path.insert(0, (REPO + '/share'))
import motion  # noqa: E402

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))

class Room:
    """A made-up room: the Wi-Fi link and 8 Bluetooth devices, 10 Wi-Fi readings and ~4 beacons per device a second."""
    def __init__(self, seed):
        random.seed(seed)
        self.m = motion.Motion()
        self.m.on = True
        self.t = 1_000_000.0
        self.m.started = self.t
        self.m.kit['since'] = self.t
        self.wifi = -60.0
        self.dev = {a: random.uniform(-80, -55) for a in range(8)}
        self.offs = {a: [random.uniform(-3, 3) for _ in range(3)] for a in range(8)}
        self.drift = {a: random.choice((-1, 1)) * random.uniform(0.4, 0.9) for a in range(8)}
        self.states, self.gps = [], None          # gps: None (no fix), or (speed, error) reported every second
        self.rate, self.dup = 1, 1                 # GPS reports a second (1, 2, 5, 10); copies of each (a report per sentence)
    def run(self, secs, scene='still'):
        for i in range(int(secs * 10)):
            self.t += 0.1
            if scene == 'carried':               # every distance changes: levels drift and stay drifted
                self.wifi += random.uniform(-0.15, 0.05)
                for a in self.dev:
                    self.dev[a] += self.drift[a] * 0.1
            v = self.wifi + random.gauss(0, 0.6) + (random.gauss(0, 3) if scene == 'walker' else 0)
            self.m.wifi.append((self.t, float(round(v))))
            for a in self.dev:
                if random.random() < 0.4:
                    r = self.dev[a] + random.choice(self.offs[a]) + random.gauss(0, 1.0)
                    if scene == 'walker' and a % 2 == 0:
                        r += random.gauss(0, 5)          # someone walking by: half the links wobble, then calm down
                    self.m.ble_beacon('dev%d' % a, round(r), self.t)
            if self.gps is not None and i % (10 // self.rate) == 0:
                sp, err = self.gps() if callable(self.gps) else self.gps
                for j in range(self.dup):
                    self.m.gps_fix(3, sp, err, self.t + 0.01 * j)
            if i % 5 == 0:
                self.m.judge(self.t)
                self.states.append((round(self.t - 1_000_000.0, 1), self.m.state))
        return self.m.state

# ---------------------------------------------------------------- with a GPS fix
r = Room(3)
r.gps = lambda: (abs(random.gauss(0.15, 0.1)), None)     # standing still: the usual jitter
r.run(100)
check('standing still with a fix: STILL, the kit "still" by GPS', r.m.state == 'still' and r.m.kit['state'] == 'still' and r.m.kit['gps'], (r.m.state, r.m.kit))
r.gps = lambda: (random.choice((0.2, 0.5, 0.6, 0.9, 0.3, 0.1)), None)  # jitter with one fast-looking fix now and then
r.run(30)
check('...GPS jitter (a single 0.9 m/s now and then): never "kit moving"', all(s != 'kit moving' for t, s in r.states[-60:]), r.m.kit)
r.gps = (1.0, 1.6)
r.run(10)
check('...a poor fix (1.0 m/s, error 1.6): not trusted, no "kit moving"', r.m.state != 'kit moving' and r.m.kit['state'] == 'still', r.m.kit)
r.gps = lambda: (abs(random.gauss(0.15, 0.1)), None)
r.run(20)
n_ev = len(r.m.events)
r.gps = (1.3, 0.3)                                       # picked up and carried at a walking pace
r.run(6, 'carried')
check('carried at 1.3 m/s: "kit moving" within 6 s (5 fixes)', r.m.state == 'kit moving' and r.m.kit['state'] == 'moving' and r.m.kit['speed'] == 1.3, (r.m.state, r.m.kit))
r.run(30, 'carried')
check('...nothing counted as movement around it while carried (no new events; Bluetooth hits paused)', len(r.m.events) <= n_ev
      and not any(r.m.by.values()) and all(s == 'kit moving' for t, s in r.states[-60:]), (len(r.m.events), n_ev, r.m.by))
snap = r.m.snapshot()
check('...the snapshot says so: state, speed, GPS', snap['state'] == 'kit moving' and snap['kit']['state'] == 'moving' and snap['kit']['speed'] == 1.3 and snap['kit']['gps'])
r.gps = lambda: (abs(random.gauss(0.1, 0.08)), None)    # set down
r.run(6)
check('...set down: still "kit moving" until 8 slow fixes in a row', r.m.state == 'kit moving', r.m.state)
r.run(4)
check('...then the new place is learnt afresh (learning), one stop counted', r.m.state == 'learning' and r.m.kit['state'] == 'still' and r.m.kit['stops'] == 1, (r.m.state, r.m.kit))
r.run(60)
check('...and judged again: STILL', r.m.state == 'still', r.m.state)
r.gps = (2.6, None)                                      # in a car: one fix clearly fast is enough
r.run(2.5, 'carried')
check('clearly fast (2.6 m/s): "kit moving" at the second fix', r.m.state == 'kit moving', r.m.state)
r.gps = None                                             # into a building: the fix is lost
r.run(15, 'carried')
check('...the fix lost: still "kit moving" for 20 s', r.m.state == 'kit moving', r.m.state)
r.run(10)
check('...then the move is over: the kit "unknown", the place learnt afresh', r.m.kit['state'] == 'unknown' and r.m.state == 'learning' and r.m.kit['stops'] == 2, (r.m.state, r.m.kit))

# a movement around the kit that began just before the GPS confirmed the kit's own move is taken back
r = Room(5)
r.gps = lambda: (abs(random.gauss(0.15, 0.1)), None)
r.run(120)
r.m.events.append([r.t - 2, None, 1.5, 'b', False])     # as if the first steps had looked like movement around it
r.m.state = 'moving'
r.gps = (1.4, 0.2)
r.run(5.5, 'carried')
check('a "movement" that began in the 8 s before the kit was seen moving is taken back', r.m.state == 'kit moving' and not r.m.events, r.m.events)

# ---------------------------------------------------------------- without a fix
r = Room(7)
r.run(150)
check('no GPS: the kit "unknown", the room STILL', r.m.kit['state'] == 'unknown' and not r.m.kit['gps'] and r.m.state == 'still', (r.m.state, r.m.kit))
r.run(20, 'walker')
moved = any(s == 'moving' for t, s in r.states[-40:])
r.run(40)
check('someone walks by (half the links wobble, then calm down): a movement, not the kit', moved and r.m.events and r.m.events[-1][4] is False, list(r.m.events)[-1:] or r.states[-40:])
r.run(60)
n = len(r.m.events)
r.run(25, 'carried')                                    # carried a few metres without a fix: everything settles elsewhere
r.run(25)
check('carried without a fix: the movement is marked as the kit itself afterwards, the room learnt again',
      len(r.m.events) > n and r.m.events[-1][4] is True and r.m.kit['stopped'] > 0, (list(r.m.events)[-1:], r.m.state))
snap = r.m.snapshot()
check('...the snapshot marks that movement', snap['events'][-1][4] is True)
# with a fix that says "still", a change of every level is not taken for the kit (the GPS knows better)
r = Room(9)
r.gps = lambda: (abs(random.gauss(0.1, 0.08)), None)
r.run(150)
n = len(r.m.events)
r.run(25, 'carried')                                    # levels move (as if the room changed), but the GPS says still
r.run(25)
check('the GPS says still: never marked as the kit', r.m.kit['state'] == 'still' and all(e[4] is False for e in list(r.m.events)[n:]), list(r.m.events)[n:])

# ---------------------------------------------------------------- a GPS that reports more often than once a second
# (job 360: the kit's gpsd answered with about 5 reports a second; job 359 counted reports, so a moment of jitter could
# look like 5 seconds of walking, and 1.6 s of standing like a stop)
class Jitter:
    """A still GPS's speed, 5 reports a second: a few tenths that drift (one report much like the last), and now and then
    a moment (about a second) of 0.9-1.2 m/s."""
    def __init__(self):
        self.v, self.burst = 0.15, 0
    def __call__(self):
        if self.burst > 0:
            self.burst -= 1
            return random.uniform(0.9, 1.2), None
        if random.random() < 0.01:
            self.burst = 5
        self.v = min(0.5, max(0.0, self.v + random.gauss(0, 0.03)))
        return self.v, None
r = Room(11)
r.rate, r.gps = 5, Jitter()
r.run(180)
check('a 5 Hz GPS standing still, a moment of 1 m/s now and then: never "kit moving", never a stop', all(s != 'kit moving' for t, s in r.states)
      and r.m.kit['stops'] == 0 and r.m.kit['state'] == 'still', r.m.kit)
r = Room(12)
r.dup = 5                                                # a 1 Hz GPS that gpsd reports once per NMEA sentence
r.gps = lambda: (random.uniform(0.9, 1.1), None) if random.random() < 0.08 else (abs(random.gauss(0.15, 0.1)), None)
r.run(180)
check('a 1 Hz GPS reported 5 times a fix, now and then one fix of 1 m/s: never "kit moving"', all(s != 'kit moving' for t, s in r.states)
      and r.m.kit['stops'] == 0, r.m.kit)
walk = lambda: (max(0.0, random.gauss(1.3, 0.15)), None)
stand = lambda: (abs(random.gauss(0.1, 0.05)), None)
for rate in (5, 10):
    r = Room(13 + rate)
    r.rate, r.gps = rate, stand
    r.run(100)
    r.gps = walk
    r.run(6, 'carried')
    check('a %d Hz GPS, carried at 1.3 m/s: "kit moving" within 6 s, the speed shown about 1.3' % rate, r.m.state == 'kit moving'
          and 1.0 <= r.m.snapshot()['kit']['speed'] <= 1.6, (r.m.state, r.m.kit))
    r.gps = stand
    r.run(3)
    check('...a 3 s pause (a door, a crossing): still "kit moving", no stop yet', r.m.state == 'kit moving' and r.m.kit['stops'] == 0, (r.m.state, r.m.kit))
    r.gps = walk
    r.run(10, 'carried')
    r.gps = stand
    r.run(6)
    check('...set down: still "kit moving" 6 s later (8 slow seconds, not 8 reports)', r.m.state == 'kit moving', (r.m.state, r.m.kit))
    r.run(4)
    check('...then the new place learnt afresh, one stop', r.m.state == 'learning' and r.m.kit['stops'] == 1, (r.m.state, r.m.kit))

# ---------------------------------------------------------------- the gpsd reader, on a stand-in gpsd
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(('127.0.0.1', 0)); srv.listen(2)
port = srv.getsockname()[1]
got = []
def gpsd():
    for _ in range(2):                                    # two connections: the second after the first is closed
        c, _a = srv.accept()
        got.append(c.recv(200))
        c.sendall(b'{"class":"VERSION","release":"3.25"}\n')
        for sp in (0.1, 1.3, 1.4):
            c.sendall(json.dumps({'class': 'TPV', 'mode': 3, 'speed': sp, 'eps': 0.2, 'lat': 1.0, 'lon': 2.0}).encode() + b'\n')
            time.sleep(0.05)
        c.sendall(b'{"class":"TPV","mode":1}\n{"class":"SKY"}\nnot json\n')
        time.sleep(0.2)
        c.close()
threading.Thread(target=gpsd, daemon=True).start()
motion.GPSD = ('127.0.0.1', port)
m = motion.Motion()
m.on = True
threading.Thread(target=m.gps_loop, daemon=True).start()
t0 = time.time()
while time.time() - t0 < 9 and len(m.gpsq) < 8:
    time.sleep(0.1)
m.on = False
q = list(m.gpsq)
check('the gpsd reader: asks for the JSON watch, keeps the fixes (mode, speed, error) and the no-fix reports', got and b'?WATCH={"enable":true,"json":true}' in got[0]
      and [(x[1], x[2], x[3]) for x in q[:4]] == [(3, 0.1, 0.2), (3, 1.3, 0.2), (3, 1.4, 0.2), (1, None, None)], q[:4])
check('...and connects again when gpsd closes', len(got) == 2 and len(q) == 8, (len(got), len(q)))
m2 = motion.Motion()
m2.gps_fix('3', 'fast', None)
m2.gps_fix(3, -1, None)
m2.gps_fix(3, True, 'x')
check('bad reports: a mode that is not a number is dropped; a bad speed or error is kept as unknown', [(x[1], x[2], x[3]) for x in m2.gpsq] == [(3, None, None), (3, None, None)], list(m2.gpsq))
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
