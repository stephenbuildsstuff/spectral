# SPDX-License-Identifier: GPL-3.0-or-later
"""The receiver's name for Lime radios, with no GNU Radio and no radio: it asks SoapySDR for Lime Suite NG's
'driver=limesuiteng' (the only Lime software that knows the LimeSDR Micro), moves a setting saved with the old
default 'driver=lime' over to it, and tries the older Lime Suite's 'driver=lime' only when no Lime Suite NG radio
answers and the name is the default one. GNU Radio and gr-osmosdr are stand-ins: the flowgraph stops at the radio.
Run: python3 test_soapy_name.py"""
import importlib.util
import json
import os
import sys
import tempfile
import types

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
os.environ.pop('DIGI_LISTEN_SIM', None)
os.environ.pop('DIGI_LISTEN_FAKE', None)
ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))


class _Any:
    """Stands in for every GNU Radio class, block and constant."""
    def __init__(self, *a, **k):
        pass

    def __call__(self, *a, **k):
        return _Any()

    def __getattr__(self, name):
        return _Any()


def _module(name):
    m = types.ModuleType(name)
    m.__getattr__ = lambda attr: _Any
    return m


for name in ('gnuradio', 'gnuradio.gr', 'gnuradio.analog', 'gnuradio.blocks', 'gnuradio.filter'):
    sys.modules[name] = _module(name)
for sub in ('gr', 'analog', 'blocks', 'filter'):
    setattr(sys.modules['gnuradio'], sub, sys.modules['gnuradio.' + sub])

spec = importlib.util.spec_from_file_location('digi_listen', os.path.join(REPO, 'share', 'digi-listen.py'))
dl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dl)
Flow = dl.flowgraph_class()
NG = 'numchan=1 soapy=0,driver=limesuiteng'
OLD = 'numchan=1 soapy=0,driver=lime'


class Opened(Exception):
    pass


class FakeSource:
    def set_sample_rate(self, rate):
        raise Opened()          # the radio opened: nothing after it matters here


def open_radio(dev, answers, soapy=None):
    """Build the flowgraph with a stand-in gr-osmosdr whose radios answer to the names `answers` accepts."""
    calls = []

    def source(args=''):
        calls.append(args)
        if not answers(args):
            raise RuntimeError('SoapySDR::Device::make() no match')
        return FakeSource()
    sys.modules['osmosdr'] = types.SimpleNamespace(source=source)
    p = {'rate': 2000000, 'direct': 0, 'dev': dev, 'bias': False}
    if soapy is not None:
        p['soapy'] = soapy
    try:
        Flow(p, 100e6, 1)
    except Opened:
        return 'opened', calls
    except RuntimeError:
        return 'failed', calls
    return 'did not stop', calls


check('the default name is Lime Suite NG\'s', dl.DEFAULTS['soapy'] == 'driver=limesuiteng', dl.DEFAULTS['soapy'])
r = open_radio('soapy', lambda a: a.endswith('driver=limesuiteng'))
check('a Lime Suite NG radio opens at the first try', r == ('opened', [NG]), r)
r = open_radio('soapy', lambda a: a.endswith('driver=lime'))
check('an older LimeSDR on the old Lime Suite opens at the second try', r == ('opened', [NG, OLD]), r)
r = open_radio('soapy', lambda a: False)
check('no Lime radio at all: fails after both names', r == ('failed', [NG, OLD]), r)
r = open_radio('soapy', lambda a: False, soapy='driver=uhd')
check('a name chosen by hand is not swapped for the old one', r == ('failed', ['numchan=1 soapy=0,driver=uhd']), r)
r = open_radio('rtl', lambda a: False)
check('the RTL-SDR failing is not retried as a Lime', r == ('failed', ['numchan=1 rtl=0']), r)

with tempfile.TemporaryDirectory() as tmp:
    rx = dl.Receiver.__new__(dl.Receiver)
    rx.cfg = os.path.join(tmp, 'listen.json')
    check('no saved settings: Lime Suite NG\'s name', rx.load_settings()['soapy'] == 'driver=limesuiteng')
    json.dump({'soapy': 'driver=lime'}, open(rx.cfg, 'w'))
    s = rx.load_settings()['soapy']
    check('a setting saved with the old default moves to the new name', s == 'driver=limesuiteng', s)
    json.dump({'soapy': 'driver=lime,serial=1234'}, open(rx.cfg, 'w'))
    s = rx.load_settings()['soapy']
    check('a hand-made name that mentions lime is kept', s == 'driver=lime,serial=1234', s)

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
