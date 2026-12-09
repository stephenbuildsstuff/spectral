# SPDX-License-Identifier: GPL-3.0-or-later
import json, socket, sys
def req(rt, mesh, obj, timeout=20):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(timeout)
    s.connect(rt + '/digi-radio/mesh-%s.sock' % mesh)
    s.sendall((json.dumps(obj) + '\n').encode())
    buf = b''
    while not buf.endswith(b'\n'):
        d = s.recv(65536)
        if not d: break
        buf += d
    s.close()
    return json.loads(buf)
if __name__ == '__main__':
    print(json.dumps(req(sys.argv[1], sys.argv[2], json.loads(sys.argv[3])), indent=1)[:3000])
