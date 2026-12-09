# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 368 (off the kit): the kit's map-tile cache in radio_hub.tile_fetch — fetch with a User-Agent that names the app,
cache on disk, serve from disk for a week, then ask again with If-Modified-Since (the OpenStreetMap tile policy), serve
the old tile when the upstream cannot be reached, and return nothing (-> a blank tile) when there is no tile at all."""
import http.server, importlib.machinery, importlib.util, os, struct, tempfile, threading, time, zlib, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
loader = importlib.machinery.SourceFileLoader('rh', os.path.join(ROOT, 'share', 'radio_hub.py'))
spec = importlib.util.spec_from_loader('rh', loader); RH = importlib.util.module_from_spec(spec); loader.exec_module(RH)

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))

# a known-good 1x1 PNG from the module's blank, plus a distinct upstream tile
def png1x1(rgba):
    def ch(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    ihdr = struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', ihdr) + ch(b'IDAT', zlib.compress(b'\x00' + bytes(rgba), 9)) + ch(b'IEND', b'')
TILE = png1x1([10, 20, 30, 255])
TILE2 = png1x1([40, 50, 60, 255])

hits = {'n': 0, 'ua': [], 'ims': [], 'mode': 'ok', 'tile': TILE}
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        hits['n'] += 1; hits['ua'].append(self.headers.get('User-Agent', '')); hits['ims'].append(self.headers.get('If-Modified-Since'))
        if hits['mode'] == 'ok':
            t = hits['tile']
            self.send_response(200); self.send_header('Content-Type', 'image/png'); self.send_header('Content-Length', str(len(t))); self.end_headers(); self.wfile.write(t)
        elif hits['mode'] == 'same':
            self.send_response(304); self.end_headers()
        else:
            self.send_error(403, 'blocked')
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

cache = tempfile.mkdtemp()
RH.TILE_UPSTREAM = 'http://127.0.0.1:%d/{z}/{x}/{y}.png' % port
RH.TILE_CACHE = cache

check('the blank tile is a valid PNG', RH.TILE_BLANK[:8] == b'\x89PNG\r\n\x1a\n' and len(RH.TILE_BLANK) > 40)

d1 = RH.tile_fetch(2, 1, 3)
check('first fetch returns the upstream tile', d1 == TILE, len(d1 or b''))
check('one upstream request so far', hits['n'] == 1, hits['n'])
check('the fetch names the app in its User-Agent, not a library default', hits['ua'] and hits['ua'][0].startswith('Spectral/'), hits['ua'][:1])
check('a first fetch is not conditional', hits['ims'] == [None], hits['ims'])
check('the tile was cached on disk', os.path.isfile(os.path.join(cache, '2/1/3.png')))

d2 = RH.tile_fetch(2, 1, 3)
check('second fetch returns the same tile', d2 == TILE)
check('served from disk: no new upstream request (for a week)', hits['n'] == 1, hits['n'])

# a cached tile is served even when the upstream is down
hits['mode'] = 'fail'
d3 = RH.tile_fetch(2, 1, 3)
check('a cached tile still serves when the upstream is down', d3 == TILE and hits['n'] == 1, hits['n'])

# a new, uncached tile with the upstream failing -> None (handler then sends the blank tile)
d4 = RH.tile_fetch(5, 9, 9)
check('an uncached tile with the upstream failing returns None', d4 is None)
check('a failed fetch is not cached', not os.path.exists(os.path.join(cache, '5/9/9.png')))

# a week later the cached tile is asked about again, conditionally
fp = os.path.join(cache, '2/1/3.png')
def age(days):
    t = time.time() - days * 86400
    os.utime(fp, (t, t))
age(6.9)
n = hits['n']
check('a tile less than a week old is not asked about again', RH.tile_fetch(2, 1, 3) == TILE and hits['n'] == n, hits['n'] - n)
age(8)
hits['mode'] = 'same'
d5 = RH.tile_fetch(2, 1, 3)
check('a tile more than a week old is asked about with If-Modified-Since', hits['n'] == n + 1 and hits['ims'][-1], hits['ims'][-1:])
check('...not modified: the cached tile is served and kept another week', d5 == TILE and time.time() - os.stat(fp).st_mtime < 60)
age(8)
hits['mode'] = 'fail'
check('...upstream down: the old tile is still served', RH.tile_fetch(2, 1, 3) == TILE and os.path.isfile(fp))
hits['mode'], hits['tile'] = 'ok', TILE2
check('...a new tile replaces the old one', RH.tile_fetch(2, 1, 3) == TILE2 and open(fp, 'rb').read() == TILE2)

srv.shutdown()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
