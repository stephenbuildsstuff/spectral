# SPDX-License-Identifier: GPL-3.0-or-later
"""netreport: a draft report from one case of the radio app's Network screen.   (Spectral, 16 Nov 2026)

write(case_folder) makes report.html in the case folder: a plain page that prints well. body(case_folder) gives the
same content without the page around it, for the app's own screen. It is a draft: flags and guesses are rules of
thumb, and a person checks every line before a customer sees it.
"""
import html
import ipaddress
import json
import os
import time

TIER = {'quick': 'Quick scan', 'profile': 'Profile scan', 'deep': 'Deep scan', 'others': 'Other networks',
        'inside': 'Look inside another network'}
TIER_DID = {
    'quick': 'found the devices on the connected range and checked their 100 most common TCP ports',
    'profile': 'found the devices, then checked 1,000 TCP ports and a few UDP ports on each, asked what software answers, '
               'and guessed the system',
    'deep': 'checked all 65,535 TCP ports and a list of UDP ports on the chosen devices, with full version checks and '
            "nmap's safe scripts",
    'others': 'tried the usual router and first addresses of common private ranges, to see which answer from this network',
    'inside': 'searched one answering network for devices and checked a short list of telling ports on them'}
CSS = """
body { font: 15px/1.45 "DejaVu Sans", Arial, sans-serif; color: #16211c; background: #fff; margin: 28px auto; max-width: 900px; padding: 0 22px; }
h1 { font-size: 26px; margin: 0 0 2px; } h2 { font-size: 18px; margin: 26px 0 8px; border-bottom: 2px solid #1fae68; padding-bottom: 3px; }
h3 { font-size: 15px; margin: 14px 0 4px; }
.sub { color: #55665e; margin: 0 0 12px; } .draft { background: #fff4d6; border: 1px solid #e0b030; border-radius: 6px; padding: 8px 12px; margin: 12px 0; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 10px; font-size: 13.5px; }
th, td { text-align: left; vertical-align: top; padding: 5px 8px; border-bottom: 1px solid #d5dfda; }
th { background: #eef4f1; font-size: 12px; letter-spacing: .04em; text-transform: uppercase; color: #3d4f47; }
.mono, td.a { font-family: "DejaVu Sans Mono", Consolas, monospace; white-space: nowrap; }
ul { margin: 4px 0 8px 20px; padding: 0; } li { margin: 2px 0; }
.flag { color: #9a4a00; } .quiet { color: #55665e; } .big { font-size: 22px; font-weight: 700; }
.cards { display: flex; gap: 12px; flex-wrap: wrap; margin: 8px 0; } .card { flex: 1 1 150px; border: 1px solid #d5dfda; border-radius: 8px; padding: 8px 12px; }
.dev { border: 1px solid #d5dfda; border-left: 4px solid #e08a1e; border-radius: 6px; padding: 8px 12px; margin: 8px 0; page-break-inside: avoid; }
pre { white-space: pre-wrap; word-break: break-all; font: 11.5px/1.35 "DejaVu Sans Mono", Consolas, monospace; background: #f3f6f4; padding: 8px; border-radius: 6px; }
@media print { body { margin: 0; max-width: none; } h2 { page-break-after: avoid; } }
"""


def e(v):
    return html.escape(str(v if v is not None else ''))


def when(t, day=True):
    if not t:
        return ''
    lt = time.localtime(t)
    clock = time.strftime('%I:%M %p', lt).lstrip('0')
    return ('%d %s, %s' % (lt.tm_mday, time.strftime('%B %Y', lt), clock)) if day else clock


def took(a, b):
    if not a or not b:
        return ''
    s = max(0, int(b - a))
    return '%d s' % s if s < 90 else '%d min' % round(s / 60)


def load(d, name, default):
    try:
        with open(os.path.join(d, name), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def what(p):
    g = p.get('guess')
    if not g:
        return 'not identified'
    return g + {'sure': '', 'likely': ' (likely)', 'guess': ' (a guess)'}.get(p.get('confidence'), '')


def port_text(q):
    bits = ['%s/%s' % (q['port'], q['proto']), q.get('name') or '']
    if q.get('product'):
        bits.append(('%s %s' % (q['product'], q.get('version') or '')).strip())
    return ' '.join(b for b in bits if b)


def inside_words(a):
    """What looking inside another network showed, in one sentence."""
    ins = a.get('inside')
    if not ins:
        return 'Answers from here (%s). Not looked into.' % ', '.join(a.get('answered') or []) if a.get('answered') else 'Not looked into.'
    hosts = ins.get('hosts') or []
    if not hosts:
        return 'Nothing answered inside it.'
    last = {int(h.rsplit('.', 1)[1]) for h in hosts}
    if len(hosts) <= 2 and last <= {1, 254}:
        return ('Only %s answered: often the router\'s own address in that network. Its devices did not answer from here.'
                % ' and '.join(hosts))
    ports = ins.get('ports') or {}
    pt = ', '.join('%s (%d)' % (k, v) for k, v in sorted(ports.items(), key=lambda kv: int(kv[0])))
    return '%d devices answer from here%s%s' % (len(hosts), ('. Open across the boundary: port ' + pt) if pt else '. No port of the short list was open',
                                                 ('. Note: ' + ins['note']) if ins.get('note') else '.')


def body(d):
    meta = load(d, 'case.json', {})
    profs = load(d, 'profiles.json', [])
    others = load(d, 'others.json', None)
    link = meta.get('link') or {}
    net = meta.get('net', '?')
    try:
        netobj = ipaddress.ip_network(net)
    except ValueError:
        netobj = None
    here = [p for p in profs if not p.get('other') and not p.get('is_kit')]
    there = [p for p in profs if p.get('other')]
    flagged = [p for p in profs if p.get('flags')]
    runs = meta.get('runs') or []
    done = [r for r in runs if r.get('state') in ('done', 'stopped')]
    o = []
    o.append('<h1>Network check: draft</h1>')
    o.append('<p class="sub">%s %s%s · %s · Spectral</p>'
             % (e(link.get('label') or 'Network'), e(net), (' ("%s")' % e(link['name'])) if link.get('name') else '',
                e(when(meta.get('created')))))
    o.append('<div class="draft"><b>Draft.</b> Made on the kit from what the network answered. The flags and the guesses at what '
             'a device is are rules of thumb: a person checks every line before this goes to a customer.</div>')
    # in short
    ans = (others or {}).get('answering') or []
    open_nets = [a for a in ans if (a.get('inside') or {}).get('hosts') and 'devices answer' in inside_words(a)]
    o.append('<h2>In short</h2><div class="cards">')
    o.append('<div class="card"><div class="big">%d</div>devices found on %s</div>' % (len(here), e(net)))
    o.append('<div class="card"><div class="big">%d</div>devices flagged for attention</div>' % len(flagged))
    if others:
        o.append('<div class="card"><div class="big">%d</div>other networks answer from here%s</div>'
                 % (len(ans), (', %d with devices in reach' % len(open_nets)) if ans else ''))
    else:
        o.append('<div class="card"><div class="big">–</div>other networks: not tested</div>')
    o.append('</div>')
    kinds = sorted({r['kind'] for r in done}, key=list(TIER).index)
    if kinds:
        o.append('<p>Done: %s.</p>' % e(', '.join(TIER[k].lower() for k in kinds)))
    else:
        o.append('<p class="quiet">No scan has finished yet.</p>')
    if link.get('kind') == 'wifi' and len(here) <= 1 and any(r['kind'] in ('quick', 'profile') for r in done):
        o.append('<p>Only the router answered on this Wi-Fi. That is what a Wi-Fi network does when it keeps its devices apart '
                 '(client isolation), as guest networks should.</p>')
    # flagged
    o.append('<h2>Devices that deserve attention</h2>')
    if not flagged:
        o.append('<p class="quiet">%s</p>' % ('No device was flagged.' if any(r['kind'] in ('quick', 'profile', 'deep') for r in done)
                                                else 'No scan has looked at the devices yet.'))
    for p in sorted(flagged, key=lambda p: -len(p['flags'])):
        o.append('<div class="dev"><h3><span class="mono">%s</span> · %s</h3>' % (e(p['ip']), e(what(p))))
        facts = [x for x in (p.get('maker') and 'Maker: ' + p['maker'], p.get('names') and 'Names itself: ' + ', '.join(p['names']),
                             p.get('model') and 'Model: ' + p['model'], p.get('firmware') and 'Firmware: ' + p['firmware'],
                             p.get('os') and 'System (a guess): ' + p['os'],
                             p.get('other') and 'In another network (%s), reached from %s' % (p.get('net'), net)) if x]
        if facts:
            o.append('<p class="quiet">%s</p>' % e(' · '.join(facts)))
        o.append('<ul>%s</ul>' % ''.join('<li class="flag">%s</li>' % e(f) for f in p['flags']))
        if p.get('ports'):
            o.append('<p class="quiet">Open: %s</p>' % e('; '.join(port_text(q) for q in p['ports'][:30])))
        if not p.get('deep'):
            o.append('<p class="quiet">No deep scan yet.</p>')
        o.append('</div>')
    # other networks
    o.append('<h2>Other networks reachable from here</h2>')
    if not others:
        o.append('<p class="quiet">Not tested.</p>')
    else:
        path = others.get('path') or []
        hops = [h.get('addr') or ('the provider' if h['kind'] == 'outside' else '(no answer)') for h in path]
        reach = others.get('reach', 0)
        o.append('<p>Way out of this network: %s. The probes were allowed to pass %d router(s) (%s). %d private ranges were %s.</p>'
                 % (e(' → '.join(hops)) if hops else 'not seen', reach,
                    "the default: this network's own router" if others.get('reach_how') == 'default' else 'set by hand',
                    others.get('tried', 0),
                    'on the list, but the search was stopped early: only part of them was tried' if others.get('partial') else 'tried'))
        more = (others.get('private_routers') or 0) - reach
        if more > 0:
            o.append('<p class="quiet">%d more private router(s) on the way out were not passed: they may belong to the site or to '
                     'the internet provider. The ranges next to them were left out.</p>' % more)
        if ans:
            o.append('<table><tr><th>Range</th><th>Why tried</th><th>What was found</th></tr>')
            for a in ans:
                o.append('<tr><td class="a">%s</td><td>%s</td><td>%s</td></tr>' % (e(a['net']), e(a.get('why')), e(inside_words(a))))
            o.append('</table>')
        else:
            o.append('<p>No other private range answered from this network.</p>')
        if others.get('skipped'):
            o.append('<p class="quiet">Not tried, because the kit was connected to them itself: %s.</p>' % e(', '.join(others['skipped'])))
        if there:
            o.append('<h3>Devices found in other networks</h3><table><tr><th>Address</th><th>Network</th><th>Open across the boundary</th></tr>')
            for p in there:
                o.append('<tr><td class="a">%s</td><td class="a">%s</td><td>%s</td></tr>'
                         % (e(p['ip']), e(p.get('net')), e('; '.join(port_text(q) for q in p['ports'][:20]) or 'none of the ports checked')))
            o.append('</table>')
    # all devices
    o.append('<h2>All devices on %s</h2>' % e(net))
    if here:
        o.append('<table><tr><th>Address</th><th>Maker</th><th>What it is</th><th>Open ports</th><th>Flags</th></tr>')
        for p in here:
            ports = '; '.join(port_text(q) for q in p['ports'][:12]) + (' …' if len(p['ports']) > 12 else '')
            o.append('<tr><td class="a">%s</td><td>%s</td><td>%s%s</td><td>%s</td><td>%s</td></tr>'
                     % (e(p['ip']), e(p.get('maker') or ''), e(what(p)), (' · ' + e(', '.join(p['names'][:2]))) if p.get('names') else '',
                        e(ports or ('none seen' if p.get('sources') and len(p['sources']) > 1 else 'not checked')),
                        len(p['flags']) or ''))
        o.append('</table>')
    else:
        o.append('<p class="quiet">None found yet.</p>')
    # what was done
    o.append('<h2>What was done</h2>')
    if runs:
        o.append('<table><tr><th>When</th><th>Scan</th><th>What it did</th><th>Speed</th><th>Result</th></tr>')
        for r in runs:
            res = {'done': 'finished', 'stopped': 'stopped early', 'failed': 'not done'}.get(r.get('state'), '')
            if r.get('err'):
                res += ': ' + r['err']
            if r.get('notes'):
                res += '. ' + ' '.join(r['notes'])
            did = TIER_DID.get(r['kind'], '')
            if r.get('targets'):
                did += ' (%s)' % ', '.join(r['targets'])
            o.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>at most %s packets a second</td><td>%s, %s</td></tr>'
                     % (e(when(r.get('started'), False)), e(TIER.get(r['kind'], r['kind'])), e(did), r.get('rate', '?'),
                        e(res), e(took(r.get('started'), r.get('ended')))))
        o.append('</table>')
    left = meta.get('left_out') or []
    o.append('<p>Left out: the kit itself%s.</p>' % ((', and %s (on the kit\'s never-touch list)' % e(', '.join(left))) if left else ''))
    if link.get('capped') and netobj is not None:
        o.append('<p>The network (%s) is larger than 1,024 addresses: the scans covered %s, the part around the kit.</p>'
                 % (e(net), e(link.get('scope'))))
    # limits
    o.append('<h2>How to read this</h2><ul>'
             '<li>The scans only looked: no sign-in was tried on any device and no weakness was tested.</li>'
             '<li>A flag says why a device deserves a closer look. It is not proof of a fault.</li>'
             '<li>Devices that were off, asleep or silent at the time are missing.</li>'
             '<li>A system or device type marked "likely" or "a guess" comes from how the device answers, not from the device itself.</li>'
             '<li>IPv4 only.</li></ul>')
    cmds = [c for r in runs for c in (r.get('cmds') or [])]
    if cmds:
        o.append('<h2>The exact commands</h2><pre>%s</pre>' % e('\n'.join(cmds)))
    return '\n'.join(o)


def write(d):
    meta = load(d, 'case.json', {})
    page = ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>Network check (draft): %s</title>\n<style>%s</style></head>\n'
            '<body>\n%s\n<p class="quiet">Draft written %s.</p>\n</body></html>\n' % (e(meta.get('net', '')), CSS, body(d), e(when(time.time()))))
    path = os.path.join(d, 'report.html')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(page)
    return path
