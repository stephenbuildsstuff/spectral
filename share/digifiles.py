# SPDX-License-Identifier: GPL-3.0-or-later
"""digifiles: the Files screen's backend - the operator's own captures, recordings and notes, reachable without
leaving Spectral.

Why this exists. The kit is a Linux computer with a file manager and a terminal, so on paper this is redundant.
It is not: Spectral runs full screen on a D-pad, and in the field you cannot drop out to a desktop. A PortaPack
has a File Manager and a Notepad for exactly this reason, and if this kit is to replace one it needs the same
reach - browse what you just captured, write a note against it, and clear it down before the next engagement.

What it will touch, and nothing else:
  ~/Recordings/Radio      sound and raw I/Q from the Rec tab
  ~/Recordings/SubGHz     the Remotes screen's captures
  ~/Recordings/Wardrive   the survey logs: network names and where they were heard
  ~/Recordings/Trackers   trackers the kit flagged as following you: when, where and why
  ~/Pictures/Satellites   SatDump's passes
  ~/Notes                 engagement notes written here

The survey logs and the tracker flags are here for a reason worth saying out loud: they are the files the kit
writes that hold names, addresses and coordinates together, so the operator has to be able to list, read and
clear them down from the kit's own screen rather than remembering a path at a terminal.

Every path is resolved and checked to be inside one of those roots before anything is opened, written or
deleted. A name with .. in it, a symlink pointing out, an absolute path - all refused.

ON DELETION, PLAINLY: `shred` overwrites a file's blocks and then unlinks it. On the kit's SD card that does NOT
guarantee the data is gone - flash controllers do wear levelling and copy-on-write, so the old blocks may still
exist somewhere the filesystem cannot address. This module says "shredded" and means "overwritten and unlinked",
which is a sensible hygiene step between engagements and is NOT a forensic wipe. For client data that genuinely
must not be recoverable, the whole-disk encryption and the job vault are the mechanisms, not this.
"""
import os
import sys
import re
import shutil
import time
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

HOME = os.environ.get('DIGI_FILES_HOME') or digiconf.user_home()

# name -> (path, what it holds, may notes be written here)
def _roots():
    return {
        'recordings': (os.path.join(HOME, 'Recordings', 'Radio'), 'Sound and raw I/Q from the Rec tab', False),
        'captures': (os.path.join(HOME, 'Recordings', 'SubGHz'), 'What the Remotes screen captured', False),
        'wardrive': (os.path.join(HOME, 'Recordings', 'Wardrive'), 'Survey logs: what was heard, and where', False),
        'trackers': (os.path.join(HOME, 'Recordings', 'Trackers'), 'Trackers that were flagged: when, where, why', False),
        'satellites': (os.path.join(HOME, 'Pictures', 'Satellites'), 'Weather-satellite passes', False),
        'notes': (os.path.join(HOME, 'Notes'), 'Notes written here', True),
        'flipper': (os.path.join(HOME, 'Flipper'), 'Flipper Zero apps and captures, read not run', False),
    }


ROOTS = _roots()
MAX_LIST = 400
MAX_NOTE = 64 * 1024                 # a note is a note, not a log
TEXT_EXT = {'.txt', '.md', '.json', '.csv', '.log', '.cfg', '.ini'}
# Files this screen can REPORT ON rather than just list. A .fap is a Cortex-M4 object that cannot run on this
# kit at all; a .sub is a capture this kit may or may not be able to hear or answer. Both are read and judged,
# never executed - see fapinfo.py and flipper.py, which carry the honesty.
LOOK_EXT = {'.fap': 'fap', '.sub': 'sub', '.ir': 'ir', '.rfid': 'rfid'}
MAX_LOOK = 4 * 1024 * 1024           # a .fap is tens of kB; this is a sanity bound, not a real limit
SHRED_PASSES = 1                     # see the docstring: one pass, and no pretence that this is forensic


class Denied(Exception):
    """A path outside the roots, or a request that will not be served. Nothing is touched."""


def root_of(key):
    r = ROOTS.get(str(key or ''))
    if not r:
        raise Denied('there is no such folder here')
    return r


def safe_path(key, name):
    """The real path of `name` inside root `key`, or Denied.

    Resolves symlinks before checking, so a link inside a root that points outside it is refused too.
    """
    base = os.path.realpath(root_of(key)[0])
    n = str(name or '')
    if not n or n in ('.', '..') or n.startswith('/') or '\x00' in n:
        raise Denied('that is not a file name')
    p = os.path.realpath(os.path.join(base, n))
    if p != base and not p.startswith(base + os.sep):
        raise Denied('that file is outside the folders this screen can reach')
    return p


def listing(key, limit=MAX_LIST):
    """What is in a folder, newest first. Folders are listed too, so a pass directory can be opened."""
    base = root_of(key)[0]
    out = []
    try:
        names = os.listdir(base)
    except OSError:
        return out
    for n in names:
        if n.startswith('.'):
            continue
        try:
            p = safe_path(key, n)
            st = os.stat(p)
        except (Denied, OSError):
            continue
        ext = os.path.splitext(n)[1].lower()
        out.append({'name': n, 'dir': os.path.isdir(p), 'bytes': 0 if os.path.isdir(p) else st.st_size,
                    'mtime': st.st_mtime, 'text': ext in TEXT_EXT,
                    'look': '' if os.path.isdir(p) else LOOK_EXT.get(ext, '')})
    out.sort(key=lambda e: (-e['mtime'], e['name']))
    return out[:int(limit)]


def summary():
    """One line per folder for the left-hand column: how many files, and how much space."""
    out = []
    for key, (path, what, writable) in ROOTS.items():
        n, total = 0, 0
        try:
            for e in os.scandir(path):
                if e.name.startswith('.'):
                    continue
                n += 1
                try:
                    total += 0 if e.is_dir() else e.stat().st_size
                except OSError:
                    pass
        except OSError:
            pass
        out.append({'key': key, 'what': what, 'files': n, 'bytes': total, 'writable': writable,
                    'there': os.path.isdir(path)})
    return out


def read_text(key, name, limit=MAX_NOTE):
    """A text file's contents. Refuses anything that is not text, so the page never tries to show a WAV."""
    p = safe_path(key, name)
    if os.path.isdir(p):
        raise Denied('that is a folder')
    if os.path.splitext(p)[1].lower() not in TEXT_EXT:
        raise Denied('that is not a text file')
    try:
        if os.path.getsize(p) > limit:
            raise Denied('that file is too big to show here')
        with open(p, encoding='utf-8', errors='replace') as fh:
            return fh.read(limit)
    except OSError as exc:
        raise Denied('it could not be read: %s' % str(exc)[:60])


def inspect(key, name):
    """Report on a file this screen understands, WITHOUT running it.

    A .fap is an ARM Cortex-M4 object for the Flipper's firmware: it could not execute on this kit even if
    something here tried, so the only sane thing to do with one is read it and say what it would need. A .sub
    is a sub-GHz capture, which this kit may be able to hear, decode, both or neither.

    Returns the one shape the Files screen draws, whichever it turns out to be, so a new file type is a new
    reader here and no new screen.
    """
    p = safe_path(key, name)
    kind = LOOK_EXT.get(os.path.splitext(p)[1].lower(), '')
    if not kind:
        raise Denied('there is nothing to report about that kind of file')
    if os.path.isdir(p):
        raise Denied('that is a folder')
    try:
        if os.path.getsize(p) > MAX_LOOK:
            raise Denied('that file is too big to read here')
    except OSError:
        raise Denied('it could not be read')
    if kind == 'fap':
        import fapinfo
        return fapinfo.report(p, name=os.path.basename(name))
    if kind == 'sub':
        import flipper
        return flipper.report(p, name=os.path.basename(name))
    if kind == 'ir':
        import infrared
        return infrared.report(p, name=os.path.basename(name))
    if kind == 'rfid':
        import lfrfid
        return lfrfid.report(p, name=os.path.basename(name))
    raise Denied('there is no reader for that here')


def clean_note_name(name):
    # Spaces become hyphens: these names end up in shell commands and job output, and a quoted filename is one
    # more thing to get wrong in the field.
    n = re.sub(r'\s+', '-', str(name or '').strip())
    n = re.sub(r'[^A-Za-z0-9._-]+', '', n).strip('.-')[:60]
    if not n:
        n = time.strftime('note-%Y%m%d-%H%M%S')
    return n if n.lower().endswith(('.txt', '.md')) else n + '.txt'


def write_note(name, text):
    """Write a note into ~/Notes. Notes are the only thing this screen creates."""
    base = root_of('notes')[0]
    os.makedirs(base, exist_ok=True)
    body = str(text or '')
    if len(body.encode('utf-8')) > MAX_NOTE:
        raise Denied('that note is too long')
    p = safe_path('notes', clean_note_name(name))
    tmp = p + '.new'
    with open(tmp, 'w', encoding='utf-8') as fh:
        fh.write(body)
    os.replace(tmp, p)
    return os.path.basename(p)


def shred(key, name):
    """Overwrite and delete one file. Returns what was done, in words the screen can repeat honestly.

    This is NOT a forensic wipe - see the module docstring. On flash the old blocks may survive wear levelling.
    """
    p = safe_path(key, name)
    if os.path.isdir(p):
        raise Denied('this removes files, not folders')
    if not os.path.exists(p):
        raise Denied('that file is already gone')
    size = os.path.getsize(p)
    wiped = False
    overwritten = False
    if shutil.which('shred'):
        import subprocess
        # Time in proportion to the file: a recording can be 4 GB, and a fixed two minutes ended shred part-way
        # through one, leaving it half-overwritten and still there. 2 MB a second is slower than any card it has.
        limit = 120 + size // (2 * 1024 * 1024)
        try:
            r = subprocess.run(['shred', '-u', '-n', str(SHRED_PASSES), p], capture_output=True, timeout=limit)
            wiped = overwritten = r.returncode == 0 and not os.path.exists(p)
        except subprocess.TimeoutExpired:
            wiped = False
    if not wiped:
        try:                                            # no shred, or it failed: overwrite ALL of it once, then unlink
            with open(p, 'r+b') as fh:                  # (this used to stop at 8 MB and still say "overwritten")
                left = size
                while left > 0:
                    n = min(left, 1024 * 1024)
                    fh.write(os.urandom(n))
                    left -= n
                fh.flush()
                os.fsync(fh.fileno())
            overwritten = True
        except OSError:
            pass
        try:
            os.unlink(p)
        except OSError as exc:
            raise Denied('it could not be removed: %s' % str(exc)[:60])
    return {'name': os.path.basename(p), 'bytes': size,
            'note': ('overwritten and deleted. ' if overwritten else
                     'deleted, but it could NOT be overwritten first. ') +
                    'On flash this is hygiene between engagements, not a forensic '
                    'wipe - the card may keep old blocks the filesystem cannot reach.'}
