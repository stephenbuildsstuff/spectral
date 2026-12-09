# SPDX-License-Identifier: GPL-3.0-or-later
"""What a test needs that is not part of this repository, and what it does when that is missing.

A test that cannot run here prints one line starting with SKIP and the reason, and exits with 77, the
"skipped" code of the automake test drivers; test/run_unit.py counts it as skipped rather than passed or failed.

    import needs
    needs.module('numpy')                                  # this interpreter must import numpy
    PY = needs.python('meshtastic', env='SPECTRAL_MT_PYTHON')   # an interpreter that imports meshtastic
    TOOL = needs.tool('direwolf')                          # a program on the PATH
    DIR = needs.path('SPECTRAL_MTD_DIR', 'a meshtasticd built for simulation (see test/README.md)')
"""
import importlib
import os
import shutil
import subprocess
import sys

SKIP = 77


def skip(why):
    print('SKIP ' + why, flush=True)
    sys.exit(SKIP)


def has(name):
    """This interpreter can import name (really imports it: a module can be found and still fail to load)."""
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def module(*names):
    """This interpreter imports every one of names, else the test is skipped."""
    missing = [n for n in names if not has(n)]
    if missing:
        skip('needs the Python module%s %s' % ('s' if len(missing) > 1 else '', ', '.join(missing)))


def imports(python, names):
    try:
        return subprocess.run([python, '-c', 'import ' + ', '.join(names)], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def python(*names, env=None, also=()):
    """An interpreter that imports every one of names: the one in $env if set, else this one, else any in also."""
    tried = [os.environ.get(env)] if env and os.environ.get(env) else []
    tried += [sys.executable] + [p for p in also if p and os.path.exists(p)]
    for p in tried:
        if p == sys.executable and all(has(n) for n in names):
            return p
        if p != sys.executable and imports(p, names):
            return p
    skip('needs a Python with %s%s' % (', '.join(names), (' (set %s to one)' % env) if env else ''))


def rerun_with(*names, env=None, also=()):
    """Run this test again under an interpreter that imports names, if this one does not."""
    if all(has(n) for n in names):
        return
    p = python(*names, env=env, also=also)
    sys.stdout.flush()
    os.execv(p, [p] + sys.argv)


def tool(name, why=''):
    """A program on the PATH, else the test is skipped."""
    p = shutil.which(name)
    if not p:
        skip('needs %s on the PATH%s' % (name, (': ' + why) if why else ''))
    return p


def path(env, what):
    """A file or folder named by an environment variable, else the test is skipped."""
    p = os.environ.get(env)
    if not p or not os.path.exists(p):
        skip('needs %s: set %s' % (what, env))
    return p
