# SPDX-License-Identifier: GPL-3.0-or-later
"""Write listen-bands.json the way digi-radio does (its constants + the hub's make_bands), for receiver tests."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, re, sys, types
src = open((REPO + '/bin/digi-radio')).read()
ns = {}
for name in ('CB', 'CB_NOTE', 'FRS', 'FIRE', 'FIRE_NOTE', 'NOAA', 'MURS'):
    m = re.search(r'^%s = (\{.*?\}|\(.*?\))$' % name, src, re.S | re.M)
    ns[name] = eval(m.group(1))
sys.path.insert(0, (REPO + '/share'))
hub_src = open((REPO + '/share/radio_hub.py')).read()
m = re.search(r'^AMB_NOTE = .*?\n\n', hub_src, re.S | re.M)
amb = {}
if m:
    exec("import os\n" + m.group(0).split("\n\n")[0].split("\n")[0], amb)
mod = types.ModuleType('mb')
mod.AMB_NOTE = amb.get('AMB_NOTE', {})
code = re.search(r'^def make_bands.*?(?=^# -----)', hub_src, re.S | re.M).group(0)
exec(code, mod.__dict__)
bands = mod.make_bands(ns['CB'], ns['CB_NOTE'], ns['FRS'], ns['FIRE'], ns['FIRE_NOTE'], ns['NOAA'], ns['MURS'])
json.dump(bands, open(sys.argv[1], 'w'))
print('bands:', {k: len(v['ch']) for k, v in bands.items()})
