"""Converts the camera's shakes (OTHER/default.rumblebnd: .sibcam) into one file for the engine, engine/game.c: shake()
  port/venv/Scripts/python tools/demake/convert_shake.py      -> port/demake/data/shake.dat (git-ignored: the user's game data, never share it)

A .sibcam holds the keys of a camera that starts at rest: frame, place, the tangents at both sides, the turn and its tangents, 30 frames a second.
The game adds it to its own camera, along that camera's axes: forward by z; right by the turn around y, down by that around x (it begins
at -90 degrees), rolled by that around z. Between keys: cubics with the tangents times the distance of the keys. All checked on the PC build
with the riposte's (number 80), to 0.03 m and 0.08 degrees.
File: 'DSHK', how many, {number, frames} each, then 4 floats a frame, radians: forward, right, down, roll.
"""
import os, struct, sys
import numpy as np
import convert_chr as c
from mapstats import REPO


def curve(d):
    u = lambda o: struct.unpack_from('>I', d, o)[0]
    v = np.frombuffer(d, '>f4', 3 * u(0x28), u(0x20)).reshape(-1, 3).astype(float)
    head = u(0xBC)
    keys = np.frombuffer(d, '>u4', 8 * u(head + 4), u(head)).reshape(-1, 8).astype(int)
    out = np.zeros((u(0x14) + 1, 6))
    for f in range(len(out)):
        i = min(max(int(np.searchsorted(keys[:, 0], f, 'right')) - 1, 0), max(len(keys) - 2, 0))
        a, b = keys[i], keys[min(i + 1, len(keys) - 1)]
        n = max(b[0] - a[0], 1)
        x = min(max((f - a[0]) / n, 0), 1)
        for at in (0, 1):
            p, q = a[1 + 3 * at:], b[1 + 3 * at:]
            out[f, 3 * at:3 * at + 3] = ((2 * x**3 - 3 * x * x + 1) * v[p[0]] + (x**3 - 2 * x * x + x) * n * v[p[2]] +
                                         (3 * x * x - 2 * x**3) * v[q[0]] + (x**3 - x * x) * n * v[q[1]])
    return np.stack([out[:, 2], out[:, 4], out[:, 3] + np.pi / 2, out[:, 5]], 1)


def main():
    with open(c.GAME + '/OTHER/default.rumblebnd', 'rb') as f:
        es = {e['id']: curve(e['data']) for e in c.sf.Bnd3(f.read()).entries if e['name'].lower().endswith('.sibcam')}
    to = os.path.join(REPO, 'port', 'demake', 'data', 'shake.dat')
    with open(to, 'wb') as f:
        f.write(struct.pack('<4sI', b'DSHK', len(es)) + b''.join(struct.pack('<2I', k, len(es[k])) for k in sorted(es)))
        for k in sorted(es):
            f.write(es[k].astype('<f4').tobytes())
    print('%d shakes, %.0f KB' % (len(es), os.path.getsize(to) / 1024))


if __name__ == '__main__':
    sys.exit(main())
