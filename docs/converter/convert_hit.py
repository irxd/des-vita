"""Converts a map's collision into the engine's format (engine/hit.h).
  port/venv/Scripts/python tools/demake/convert_hit.py m08_00_00_00 [h|l]
Writes port/demake/data/<map>.dhit and <map>.step (git-ignored, game data). l: the simple meshes, where stairs are ramps (default).
Triangles are in world space, listed per CELL-metre square of the ground plan.
"""
import os, struct, sys
import numpy as np
import objects
from mapstats import GAME, REPO, read
from msb import Msb
from convert_map import rotation
from hit import load_hit
from params import load_bnd

CELL = 2.0
PART = struct.Struct('<8I24s6B2x4f')                        # one part in the file; its header is 40 bytes
TRI = np.dtype([('v', '<f4', (3, 3)), ('n', '<f4', 3), ('part', '<u2'), ('surface', '<u2')])


def main(name, kind='l'):
    msb = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', name + '.msb')))
    tone = load_bnd('DRAWPARAM/a%s_drawparam.parambnd' % name[1:3])['%s_ToneMapBank' % name[:3]][1]
    picture = lambda row: [tone[row if row in tone else 0][k] for k in ('bloomBegin', 'bloomMul', 'grayKeyValue', 'minAdaptedLum', 'maxAdapredLum', 'adaptSpeed')]
    parts, tris = [], []
    for p in msb.in_use():
        if p['type'] != 'collision':
            continue
        draw, disp = msb.groups(p)
        if not any(disp):                # nothing is shown from it: not a place to stand (h7000, h7100 in m08_00)
            continue
        rot = rotation(p['rot'])
        for v, t, s in load_hit(read(os.path.join(GAME, 'MAP', name.upper(), kind + p['model'][1:] + '.hkx'))):
            w = (v * np.array(p['scale'])) @ rot.T + np.array(p['pos'])
            f = w[t]
            n = np.cross(f[:, 1] - f[:, 0], f[:, 2] - f[:, 0])
            l = np.linalg.norm(n, axis=1)
            ok = l > 1e-8
            r = np.zeros(ok.sum(), TRI)
            if np.max(s) > 255:
                raise ValueError('surface number does not fit')
            r['v'], r['n'], r['part'], r['surface'] = f[ok], n[ok] / l[ok, None], len(parts), s
            tris.append(r)
        ent = p['offset'] + struct.unpack_from('>i', msb.d, p['offset'] + 0x58)[0]
        parts.append((p['name'], draw, disp, msb.d[ent + 4], msb.d[ent + 12], msb.d[ent + 5], msb.d[ent + 6], *picture(msb.d[ent + 10])))   # rows: light on
        # characters, light the player carries, fog, scattering; then the glow's two numbers and the exposure's four
    # objects: their own shapes if they are meshes (hkx of other kinds are not read), else the box around the model
    kinds = {}
    for p, number, breaks, _ in objects.placed(msb):
        ob = kinds[p['model']] = kinds.get(p['model']) or objects.Object(p['model'])
        if p['model'] + '.hkx' not in ob.files or p['model'][:4] == 'o010' and p['model'] < 'o0105':      # bones on the floor
            continue
        shapes = [] if breaks else load_hit(ob.files[p['model'] + '.hkx'])
        if not shapes:
            lo, hi = objects.bounds(ob.flver)
            v = np.array([[(lo, hi)[i >> k & 1][k] for k in range(3)] for i in range(8)])
            shapes = [(v, np.array([[0, 4, 5], [0, 5, 1], [1, 5, 7], [1, 7, 3], [3, 7, 6], [3, 6, 2], [2, 6, 4], [2, 4, 0], [4, 6, 7], [4, 7, 5], [0, 1, 3], [0, 3, 2]]), 0)]
        rot = rotation(p['rot'])
        for v, t, s in shapes:
            f = ((v * np.array(p['scale'])) @ rot.T + np.array(p['pos']))[t]
            n = np.cross(f[:, 1] - f[:, 0], f[:, 2] - f[:, 0])
            l = np.linalg.norm(n, axis=1)
            ok = l > 1e-8
            r = np.zeros(ok.sum(), TRI)
            r['v'], r['n'], r['part'], r['surface'] = f[ok], n[ok] / l[ok, None], 0xFFFF, s & 255 | number << 8
            tris.append(r)
    tris = np.concatenate(tris)
    lo, hi = tris['v'].min((0, 1)), tris['v'].max((0, 1))
    nx, nz, x0, z0, start, flat = squares(tris['v'])
    out = os.path.join(REPO, 'port', 'demake', 'data', name + '.dhit')
    with open(out, 'wb') as f:
        f.write(b'DHIT' + struct.pack('<6I3f', 7, len(parts), len(tris), nx, nz, len(flat), x0, z0, CELL))
        for n, draw, disp, *rows in parts:
            f.write(PART.pack(*draw, *disp, n.encode('ascii', 'replace')[:23], *rows))
        f.write(tris.tobytes() + start.tobytes() + flat.tobytes())
    print('%s: %d parts, %d triangles, %d x %d cells, %d entries, %.2f MB; box %s %s' %
          (out, len(parts), len(tris), nx, nz, len(flat), os.path.getsize(out) / 1048576, lo.round(1), hi.round(1)))
    steps(name, msb)


def squares(v):
    """triangles -> the ground plan: how many squares each way, where it begins, where each square's list begins, the lists"""
    lo, hi = v.min((0, 1)), v.max((0, 1))
    x0, z0 = np.floor(lo[0] / CELL) * CELL, np.floor(lo[2] / CELL) * CELL
    nx, nz = int((hi[0] - x0) // CELL) + 1, int((hi[2] - z0) // CELL) + 1
    cells = [[] for _ in range(nx * nz)]
    a = ((v.min(1)[:, [0, 2]] - (x0, z0)) // CELL).astype(int)
    b = ((v.max(1)[:, [0, 2]] - (x0, z0)) // CELL).astype(int)
    for i in range(len(v)):
        for z in range(a[i, 1], b[i, 1] + 1):
            for x in range(a[i, 0], b[i, 0] + 1):
                cells[z * nx + x].append(i)
    start = np.cumsum([0] + [len(c) for c in cells]).astype('<u4')
    return nx, nz, x0, z0, start, np.array([i for c in cells for i in c], '<u4')


def steps(name, msb):
    """<map>.step: the detailed meshes, which the feet rest on in the original: there stairs have their steps. Without what is too steep to rest on"""
    v = []
    for p in msb.in_use():
        if p['type'] != 'collision' or not any(msb.groups(p)[1]):
            continue
        for at, t, _ in load_hit(read(os.path.join(GAME, 'MAP', name.upper(), 'h' + p['model'][1:] + '.hkx'))):
            v.append(((at * np.array(p['scale'])) @ rotation(p['rot']).T + np.array(p['pos']))[t])
    v = np.concatenate(v).astype('<f4')
    n = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    v = v[np.abs(n[:, 1]) > 0.05 * np.maximum(np.linalg.norm(n, axis=1), 1e-8)]
    nx, nz, x0, z0, start, flat = squares(v)
    out = os.path.join(REPO, 'port', 'demake', 'data', name + '.step')
    with open(out, 'wb') as f:
        f.write(b'STEP' + struct.pack('<5I3f', 1, len(v), nx, nz, len(flat), x0, z0, CELL) + v.tobytes() + start.tobytes() + flat.tobytes())
    print('%s: %d triangles, %.2f MB' % (out, len(v), os.path.getsize(out) / 1048576))


if __name__ == '__main__':
    main(*sys.argv[1:])
