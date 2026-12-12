# SPDX-License-Identifier: GPL-3.0-or-later
"""digi-radio's keeper (made on the kit, 11 Dec 2026): it runs the page server and starts it again when it dies on
its own (the kernel killed it for memory on 10 Dec), but not after a stop on purpose, not when another server holds
the port, and not more than five times in ten minutes. The page server is stood in for by short Python processes."""
import importlib.machinery, importlib.util, os, subprocess, sys, tempfile, time
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
tmp = tempfile.mkdtemp()
os.environ['HOME'] = tmp; os.environ['XDG_RUNTIME_DIR'] = tmp
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, 'bin', 'digi-radio')
loader = importlib.machinery.SourceFileLoader('digiradio', path)
spec = importlib.util.spec_from_loader('digiradio', loader)
m = importlib.util.module_from_spec(spec); loader.exec_module(m)
m.KEEP_SIZE_EVERY = 1
real_sleep = time.sleep
m.time.sleep = lambda s: real_sleep(0.01)
m.server_up = lambda: False
ok = True
def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond); print('PASS' if cond else 'FAIL', name, info)
def run_with(script):
    """script: list of (seconds alive, how it ends): 'kill9' | 'term' | 'exit0' | 'exit1'."""
    queue = list(script); started = []
    RealPopen = subprocess.Popen
    def fake(args, **kw):
        secs, how = queue.pop(0)
        code = {'kill9': 'import os,time;time.sleep(%s);os.kill(os.getpid(),9)',
                'term': 'import os,time;time.sleep(%s);os.kill(os.getpid(),15)',
                'exit0': 'import time;time.sleep(%s)', 'exit1': 'import sys,time;time.sleep(%s);sys.exit(1)'}[how] % secs
        started.append(args[-1])
        return RealPopen([sys.executable, '-c', code])
    m.subprocess.Popen = fake
    try:
        rc = m.keep_serving()
    finally:
        m.subprocess.Popen = RealPopen
    return rc, started, len(queue)
log = os.path.join(tmp, '.local/state/digi-radio/server-mem.log')
rc, started, left = run_with([(0.2, 'kill9'), (0.2, 'kill9'), (2.5, 'term')])
check('killed for memory twice: started three times, then stops on SIGTERM', rc == 0 and len(started) == 3 and left == 0, (rc, len(started)))
check('it starts the page server, not itself', set(started) == {'_serve'}, started)
txt = open(log).read()
check('the size log has the ends and a size line', txt.count('rc=-9') == 2 and 'rc=-15' in txt and 'rss=' in txt and 'threads=' in txt)
rc, started, left = run_with([(0.1, 'exit0')])
check('a clean exit is not restarted', rc == 0 and len(started) == 1, (rc, len(started)))
rc, started, left = run_with([(0.05, 'exit1')] * 7)
check('a crash loop gives up after 5 starts', rc == 1 and len(started) == 5, (rc, len(started)))
m.server_up = lambda: True
rc, started, left = run_with([(0.1, 'kill9'), (0.1, 'exit0')])
check('if another server holds the port, it is not started again', rc == 0 and len(started) == 1, (rc, len(started)))
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
