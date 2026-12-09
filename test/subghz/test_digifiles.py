# SPDX-License-Identifier: GPL-3.0-or-later
"""digifiles: the Files screen's backend. Mostly this tests what it REFUSES - a file browser reachable from a
page is exactly the thing that leaks a filesystem if the path handling is sloppy.

Run:  python3 test/subghz/test_digifiles.py
"""
import importlib
import os
import shutil
import sys
import tempfile

HOME = tempfile.mkdtemp(prefix='digifiles-home-')
os.environ['DIGI_FILES_HOME'] = HOME
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'share'))
import digifiles as F                                                        # noqa: E402
importlib.reload(F)

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


def denies(name, fn, want=''):
    try:
        fn()
    except F.Denied as exc:
        hit = want.lower() in str(exc).lower()
        check(name, hit, str(exc)[:80] if not hit else '')
        return
    except Exception as exc:
        check(name, False, 'raised %s not Denied: %s' % (type(exc).__name__, str(exc)[:50]))
        return
    check(name, False, 'it was ALLOWED')


try:
    rec = os.path.join(HOME, 'Recordings', 'Radio')
    cap = os.path.join(HOME, 'Recordings', 'SubGHz')
    os.makedirs(rec); os.makedirs(cap)
    open(os.path.join(rec, '20261201_000000_162.55MHz_NFM.wav'), 'wb').write(b'\0' * 2048)
    open(os.path.join(cap, 'back-gate.json'), 'w').write('{"code_hex": "8e 1c b4"}')
    os.makedirs(os.path.join(rec, 'a-folder'))
    open(os.path.join(HOME, 'SECRET-outside-the-roots'), 'w').write('must never be reachable')

    # --- listing
    ls = F.listing('recordings')
    check('a folder lists its files', any(e['name'].endswith('.wav') for e in ls), [e['name'] for e in ls])
    check('...with sizes', [e for e in ls if e['name'].endswith('.wav')][0]['bytes'] == 2048)
    check('...and marks folders as folders', any(e['dir'] for e in ls), ls)
    check('...and marks which files are text',
          [e['text'] for e in F.listing('captures') if e['name'].endswith('.json')] == [True])
    check('dotfiles are left out', not any(e['name'].startswith('.') for e in ls))
    check('an absent folder lists empty rather than erroring', F.listing('satellites') == [])
    denies('an unknown folder is refused', lambda: F.listing('etc'), 'no such folder')

    # --- the summary the left column shows
    s = {e['key']: e for e in F.summary()}
    check('the summary covers all six folders',
          set(s) == {'recordings', 'captures', 'wardrive', 'trackers', 'satellites', 'notes'}, list(s))
    # The two that hold names, addresses and places together are the two the operator has to be able to
    # clear down from the kit's own screen, so they are checked by name rather than by count.
    check('...including the survey logs',
          s['wardrive']['what'].lower().startswith('survey logs') and not s['wardrive']['writable'],
          s['wardrive'])
    check('...and the tracker flags', 'flagged' in s['trackers']['what'].lower()
          and not s['trackers']['writable'], s['trackers'])
    check('...counting files and bytes', s['recordings']['files'] == 2 and s['recordings']['bytes'] == 2048,
          (s['recordings']['files'], s['recordings']['bytes']))
    check('...and saying which folder is missing', s['satellites']['there'] is False)
    check('...and which one can be written to',
          s['notes']['writable'] is True and s['recordings']['writable'] is False)

    # --- THE IMPORTANT PART: what it refuses
    denies('.. is refused', lambda: F.safe_path('recordings', '../../SECRET-outside-the-roots'), 'outside')
    denies('a deeper .. is refused', lambda: F.safe_path('recordings', 'a-folder/../../../etc/passwd'), 'outside')
    denies('an absolute path is refused', lambda: F.safe_path('recordings', '/etc/passwd'), 'not a file name')
    denies('a bare .. is refused', lambda: F.safe_path('recordings', '..'), 'not a file name')
    denies('an empty name is refused', lambda: F.safe_path('recordings', ''), 'not a file name')
    denies('a null byte is refused', lambda: F.safe_path('recordings', 'a\x00b'), 'not a file name')
    link = os.path.join(rec, 'escape')
    os.symlink(os.path.join(HOME, 'SECRET-outside-the-roots'), link)
    denies('a symlink pointing out of the root is refused', lambda: F.safe_path('recordings', 'escape'), 'outside')
    check('a legitimate name resolves', F.safe_path('captures', 'back-gate.json').endswith('back-gate.json'))

    # --- reading text
    check('a text file reads back', '8e 1c b4' in F.read_text('captures', 'back-gate.json'))
    denies('a WAV is refused rather than shown as mojibake',
           lambda: F.read_text('recordings', '20261201_000000_162.55MHz_NFM.wav'), 'not a text file')
    denies('a folder is refused', lambda: F.read_text('recordings', 'a-folder'), 'is a folder')
    big = os.path.join(cap, 'huge.txt')
    open(big, 'w').write('x' * (F.MAX_NOTE + 10))
    denies('an oversized text file is refused', lambda: F.read_text('captures', 'huge.txt'), 'too big')

    # --- notes
    n = F.write_note('back gate findings', 'EV1527, fixed code, replayable.')
    check('a note is written', n == 'back-gate-findings.txt', n)
    check('...and reads back', 'EV1527' in F.read_text('notes', n))
    check('a name with nasty characters is cleaned',
          F.write_note('../../etc/passwd', 'x') == 'etcpasswd.txt', F.write_note('../../etc/passwd', 'x'))
    check('an empty name gets a dated one', F.write_note('', 'x').startswith('note-'))
    check('.md is kept as .md', F.write_note('report.md', 'x') == 'report.md')
    denies('an oversized note is refused', lambda: F.write_note('big', 'x' * (F.MAX_NOTE + 1)), 'too long')
    check('notes land only in the notes folder, never beside the recordings',
          os.path.isfile(os.path.join(HOME, 'Notes', 'back-gate-findings.txt'))
          and not os.path.exists(os.path.join(rec, 'back-gate-findings.txt')))

    # --- shred
    doomed = os.path.join(cap, 'doomed.json')
    open(doomed, 'w').write('{"x": 1}')
    r = F.shred('captures', 'doomed.json')
    check('a file is overwritten and deleted', not os.path.exists(doomed) and r['name'] == 'doomed.json', r)
    check('...and it says honestly that this is not a forensic wipe',
          'not a forensic wipe' in r['note'] and 'flash' in r['note'], r['note'][:70])
    denies('shredding a folder is refused', lambda: F.shred('recordings', 'a-folder'), 'not folders')
    denies('shredding something already gone is refused', lambda: F.shred('captures', 'doomed.json'), 'already gone')
    denies('shredding outside the roots is refused',
           lambda: F.shred('recordings', '../../SECRET-outside-the-roots'), 'outside')
    check('the file outside the roots is still there, untouched',
          os.path.isfile(os.path.join(HOME, 'SECRET-outside-the-roots')))

    # --- the docstring is explicit about what shred does and does not do
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..',
                            'share', 'digifiles.py')).read()
    check('the module itself does not overclaim', 'NOT a forensic wipe' in src and 'wear levelling' in src)
finally:
    shutil.rmtree(HOME, ignore_errors=True)

print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
