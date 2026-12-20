"""The things that stand in a map: crates, barrels, statues, corpses. Used by convert_map.py (how they look) and convert_hit.py
(what one bumps into). Numbers given to breakable ones are the same in both: their order in the map's list."""
import os, struct
import numpy as np
from anim import Anim, Skeleton, world
from mapstats import GAME, read, sf
from params import load_bnd

EVENT = {1042, 1043, 1310, 1311, 1271, 1272}                 # shown and hidden by events: keystones, the swords in them, the two walls of light
SHINY = {'o0301', 'o0400'}                                   # of those, the stone and the sword: models of their own, with bump and shine maps


def short(name):
    return name.replace('/', '\\').split('\\')[-1].lower()


class Object:
    def __init__(self, model):
        self.files = {short(e['name']): e['data'] for e in sf.Bnd3(read(os.path.join(GAME, 'OBJ', model + '.objbnd'))).entries}
        self.model = model
        self.flver = sf.Flver0(self.files[model + '.flver'])
        tpf = self.files.get(model + '.tpf')
        self.textures = {t['name'].lower(): t for t in sf.Tpf(tpf).textures} if tpf else {}

    def pose(self, number, bind):
        """Matrices that move the model's skinned vertices into the last pose of an animation"""
        ani = {short(e['name']): e['data'] for e in sf.Bnd3(self.files[self.model + '.anibnd']).entries}
        sk, a = Skeleton(ani['skeleton.hkx']), Anim(ani['a00_%04d.hkx' % number])
        p = np.array(sk.rest, float)
        if p.shape[1] < 10:
            p = np.concatenate([p, np.ones((len(p), 10 - p.shape[1]))], 1)
        p[a.bones] = a.poses[-1]
        w = np.tile(np.eye(4), (len(p), 1, 1))
        w[:, :3] = world(p, sk.parent)
        out = []
        for i, b in enumerate(self.flver.bones):
            parent = struct.unpack_from('>h', b['raw'], 28)[0]
            out.append(w[sk.names.index(b['name'])] @ np.linalg.inv(bind[i]) if b['name'] in sk.names else out[parent] if parent >= 0 else np.eye(4))
        return out


def entity(msb, p):
    """The number the event scripts know a part by, -1 if none"""
    return msb._i(p['offset'] + msb._i(p['offset'] + 0x58))


def bounds(fl):
    """Corners of the box around a model that is not skinned"""
    from convert_map import mesh_vertices
    v = np.concatenate([mesh_vertices(fl, me, np.eye(3), np.zeros(3), np.ones(3))['pos'] for me in fl.meshes])
    return v.min(0), v.max(0)


def placed(msb):
    """-> [(part, number or 0, (damage it stands, hit points) if it can break, number of the animation that poses it or -1)]. Numbered are first those
    that can break, then those an event shows and hides"""
    rows, out, late, n = load_bnd('GAMEPARAM/gameparamna.parambnd')['ObjectParam'][1], [], [], 0
    use = {p['offset'] for p in msb.in_use()}
    for p in msb.parts:
        if p['type'] != 'object' or p['offset'] not in use or p['pos'][1] < -150:    # parked far below
            continue
        ent, data = (p['offset'] + msb._i(p['offset'] + k) for k in (0x58, 0x5C))
        pose = struct.unpack_from('>h', msb.d, data + 8)[0]
        if msb._i(ent) in EVENT:
            late.append((p, pose))
            continue
        r, k = rows.get(int(p['model'][1:])) or {}, 0
        if r.get('hp', -1) > 0:
            k = n = n + 1
        out.append((p, k, (r['defense'], r['hp']) if k else None, pose))
    out += [(p, n + 1 + i, None, pose) for i, (p, pose) in enumerate(late)]
    if n + len(late) > 255:
        raise ValueError('too many numbered things')
    return out
