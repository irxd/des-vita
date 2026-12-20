"""Reads the game's walk meshes (.nvm) as placed by the MSB: what the original's enemies find their way on."""
import os, struct, sys
import numpy as np
from mapstats import GAME, read

GATE, BLOCK = 0x4000, 0x2000                             # flags: joins the next mesh; something stands on it


class Nvm:
    """verts [n, 3]; tri [m, 3] corners; near [m, 3]: triangle across the edge from corner i to i + 1, -1 = none; flags [m]"""
    def __init__(self, d):
        one, nv, ov, nt, ot, box, _, nent, oent = struct.unpack_from('>9i', d)
        if one != 1:
            raise ValueError('not a walk mesh')
        self.entities = nent
        self.verts = np.frombuffer(d, '>f4', nv * 3, ov).reshape(-1, 3).astype(float)
        t = np.frombuffer(d, '>i4', nt * 7, ot).reshape(-1, 7)
        self.tri, self.near, self.word = t[:, :3].astype(int), t[:, 3:6].astype(int), t[:, 6].astype(np.int64) & 0xFFFFFFFF
        self.flags, self.obstacles = self.word >> 16, self.word >> 2 & 0x3FFF


def convert(name):
    """All walk meshes of a section as one, joined where the edges of their gate triangles meet -> port/demake/data/<name>.nav"""
    import objects
    from convert_map import rotation
    from mapstats import REPO
    from msb import Msb
    msb = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', name + '.msb')))
    verts, near, flags = [], [], []
    for p in msb.parts:
        if p['type'] == 'navmesh':
            n = Nvm(read(os.path.join(GAME, 'MAP', name, p['model'] + '.nvm')))
            base = sum(map(len, verts))
            verts.append((n.verts * np.array(p['scale']) @ rotation(p['rot']).T + np.array(p['pos']))[n.tri])
            near.append(np.where(n.near >= 0, n.near + base, -1))
            flags.append(n.flags)
    v, near, flags = np.concatenate(verts), np.concatenate(near), np.concatenate(flags)
    gates = [(t, k) for t in np.flatnonzero(flags & GATE) for k in range(3) if near[t, k] < 0]
    joined = 0
    for t, k in gates:
        for u, j in gates:
            if u != t and abs(v[t, k] - v[u, (j + 1) % 3]).max() < .1 and abs(v[t, (k + 1) % 3] - v[u, j]).max() < .1:
                near[t, k] = u
                joined += 1
    things = [(p['pos'], k) for p, k, _, _ in objects.placed(msb) if k]

    def apart(q, tri):                                   # seen from above
        d = []
        side = []
        for i in range(3):
            a, e = tri[i, ::2], tri[(i + 1) % 3, ::2] - tri[i, ::2]
            w = np.array(q)[::2] - a
            side.append(e[0] * w[1] - e[1] * w[0])
            d.append(np.hypot(*(w - e * np.clip(w @ e / max(e @ e, 1e-9), 0, 1))))
        return 0 if min(side) >= 0 or max(side) <= 0 else min(d)
    out, shut, held = bytearray(), 0, 0
    for t in range(len(v)):
        mask, always = 0, 0
        if flags[t] & BLOCK:                             # something stands here: which of the breakable things?
            d = sorted((apart(q, v[t]), k) for q, k in things if abs(q[1] - v[t, :, 1].mean()) < 1.5)
            for far, k in d:
                if far < .35 or far == d[0][0] and far < 1.2:
                    mask |= 1 << k
            always = int(not mask)
            held += 1
            shut += always
        out += struct.pack('<9f3hH2I', *v[t].reshape(-1), *near[t], always, mask & 0xFFFFFFFF, mask >> 32)
    path = os.path.join(REPO, 'port', 'demake', 'data', name + '.nav')
    with open(path, 'wb') as f:
        f.write(struct.pack('<4s2I', b'DNAV', 1, len(v)) + out)
    seen, parts = np.zeros(len(v), bool), []             # how well it hangs together
    for s in range(len(v)):
        todo, n = [s], 0
        while todo:
            t = todo.pop()
            if not seen[t]:
                seen[t], n = True, n + 1
                todo += [x for x in near[t] if x >= 0]
        if n:
            parts.append(n)
    print('%s: %d triangles, %d edges joined, %d blocked (%d for good), connected pieces %s' % (path, len(v), joined, held, shut, sorted(parts)[::-1]))


if __name__ == '__main__':
    convert(sys.argv[1])
