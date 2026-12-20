"""A scene the game plays by itself (REMO): camera, the player's movement, and what happens when
  port/venv/Scripts/python tools/demake/convert_scene.py scn080000          the walk in the fog before the tutorial; after convert_chr.py players
  port/venv/Scripts/python tools/demake/convert_scene.py scn080200          the Dragon God strikes the player, the end of the tutorial; after convert_chr.py c6050
Writes port/demake/data/<name>.scn (engine/scene.c; git-ignored: it holds the user's game data, never share it).

Read off the files (docs/NOTES.md): each cut has a camera (.sibcam, one line for each picture, 30 a second) and one animation with everybody's bones
in the map's coordinates; scn*.tae has the events, an animation with each cut's number, each with its owner: the player, 5000 the camera, 6000 goes with the
player, 7777 a place, the map piece 7777. Seen on the PC build: the camera's rotation is y, then z, then x, it looks along its -y with z up, and its
angle is that from side to side.
"""
import os, re, struct, sys
import numpy as np
from anim import Anim, Skeleton, entries, matrices, world
from convert_chr import tae
from mapstats import GAME, REPO, read, sf
from msb import Msb
from params import load_bnd

RATE = 30
LIGHT_MAP, LIGHT_PLAYER, FOG, SCATTER, TONE, POINT, EFFECT, STEP, SOUND, TEXT, FADE_IN, FADE_OUT, LIGHT_FOG, LOW, HIGH, SPEED, GLOW_FROM, GLOW, LIGHT_OTHER = range(19)       # engine/scene.c
PLAYER, PLACE, PIECE, OTHER = 0, 1, 2, 3                           # whose an effect or a light is
# What each scene names: who plays in it besides the player (model, its number in the events), the place its effects belong to. 2500: the place moves
# along with the player; the scene has a second one (D2500_0001) that stays where the player stood; which of them an effect belongs to is not said in
# what is understood of the file, but the dust of 38302 is around the player on the PC build
WHO = {'scn080000': ((), 'D7777_0000'), 'scn080200': ((('c6050', 'c6050_0001'),), 'D2500_0000')}
PICTURE = {TONE: 'grayKeyValue', LOW: 'minAdaptedLum', HIGH: 'maxAdapredLum', SPEED: 'adaptSpeed', GLOW_FROM: 'bloomBegin', GLOW: 'bloomMul'}


def camera(d):
    """-> eye (n, 3), looking, up (n, 3), angle from side to side (n)"""
    at, n = struct.unpack_from('>I', d, 0x14 + 12)[0], struct.unpack_from('>I', d, 0x18C)[0]
    count = struct.unpack_from('>I', d, 0x14 + 20)[0]
    rows = np.frombuffer(d, '>u4', 8 * n, 0x1B0).reshape(-1, 8)
    v = np.frombuffer(d, '>f4', 3 * count, at).reshape(-1, 3).astype(float)
    a = v[rows[:, 4]]
    c, s, o, i = np.cos(a), np.sin(a), np.zeros(n), np.ones(n)
    rot = lambda *m: np.stack(m, -1).reshape(-1, 3, 3)
    m = rot(c[:, 1], o, s[:, 1], o, i, o, -s[:, 1], o, c[:, 1]) @ rot(c[:, 2], -s[:, 2], o, s[:, 2], c[:, 2], o, o, o, i) @ rot(i, o, o, o, c[:, 0], -s[:, 0], o, s[:, 0], c[:, 0])
    k = 0x1B0 + 32 * n                                   # the angle's own curve
    f = np.frombuffer(d, [('i', '>u4'), ('v', '>f4', 3)], struct.unpack_from('>I', d, k + 8)[0], k + 16)
    return v[rows[:, 1]], -m[:, :, 1], m[:, :, 2], np.interp(np.arange(n), f['i'], f['v'][:, 0])


def owners(d):
    """-> {animation: {(kind, start, first words): owner}} of a TAE's events"""
    u = lambda o, n=1: struct.unpack_from('>%dI' % n, d, o)
    out, (count, table) = {}, u(0x54, 2)
    for i in range(count):
        aid, at = u(table + 16 * i, 2)
        _, _, groups, g = u(at, 4)
        for k in range(groups):
            n, refs, head, _ = u(g + 32 * k, 4)
            kind, more = u(head, 2)
            for e in u(refs, n):
                s, _, p, _ = u(e, 4)
                what, q = u(p, 2)
                out.setdefault((aid, what, round(struct.unpack_from('>f', d, s)[0], 3), struct.unpack_from('>2i', d, q)), []).append(u(more)[0] if more else 0)
    return out


def main(name):
    files = {e['name'].replace('/', '\\').lower(): e['data'] for e in sf.Bnd3(read(os.path.join(GAME, 'REMO', name + '.remobnd'))).entries}
    cuts = sorted({int(m[1]) for n in files for m in [re.search(r'cut(\d+)', n)] if m})
    pick = lambda cut, end: next(v for k, v in files.items() if 'cut%04d' % cut in k and k.endswith(end))
    data = next(v for k, v in files.items() if k.endswith('.tae'))
    events, whose = tae(data), owners(data)
    others, place = WHO[name]
    who_ = [('', 'c0000_0000', Skeleton(entries('c0000', 'c0000.anibnd')['skeleton.hkx']))] + [(m, n, Skeleton(entries(m, m + '.anibnd')['skeleton.hkx'])) for m, n in others]
    tone = load_bnd('DRAWPARAM/a%s_drawparam.parambnd' % name[3:5])['m%s_ToneMapBank' % name[3:5]][1]
    cams, places, what, starts = [], [], [], []
    turns, roots = ([[] for _ in who_] for _ in range(2))
    still = None
    for cut in cuts:
        hkx = pick(cut, '.hkx')
        a, sk = Anim(hkx), Skeleton(hkx)
        eye, look, up, angle = camera(pick(cut, '.sibcam'))
        n, at = min(len(eye), len(a.poses)), sum(map(len, cams)) / RATE
        yaw, pitch = np.arctan2(look[:, 0], look[:, 2]), np.arcsin(look[:, 1])
        right, above = np.stack([np.cos(yaw), 0 * yaw, -np.sin(yaw)], 1), np.stack([-np.sin(yaw) * np.sin(pitch), np.cos(pitch), -np.cos(yaw) * np.sin(pitch)], 1)
        roll = np.arctan2((up * right).sum(1), (up * above).sum(1))
        cams.append(np.column_stack([eye, yaw, pitch, roll, angle])[:n])
        pose = np.tile(sk.rest, (len(a.poses), 1, 1))
        pose[:, a.bones] = a.poses
        num = {x: i for i, x in enumerate(sk.names)}
        for w, (_, called, bones) in enumerate(who_):
            order = [num.get(called + '_' + x, num.get(called) if i == 0 else None) for i, x in enumerate(bones.names)]
            missing = [x for x, i in zip(bones.names, order) if i is None]
            if missing:
                print('bones the scene does not move:', missing)
            p = np.stack([pose[:n, i] if i is not None else np.tile(bones.rest[b], (n, 1)) for b, i in enumerate(order)], 1)
            # the same parents?
            for b, i in enumerate(order):
                q = bones.parent[b]
                if i is not None and q >= 0 and sk.parent[i] != order[q]:
                    print('another parent:', bones.names[b], sk.names[sk.parent[i]])
            turns[w].append(p[..., 3:7] / np.linalg.norm(p[..., 3:7], axis=-1, keepdims=True))
            roots[w].append(p[..., :3])
        places.append(world(pose[:n], sk.parent)[:, num[place], :3, 3])
        starts.append(sum(map(len, cams[:-1])))
        for kind, s, e, w in events[cut]:
            who = whose[cut, kind, round(s, 3), w[:2]].pop(0)
            t0, t1, row = at + s, at + min(e, n / RATE), (w[0] >> 16 & 0xFFFF, w[0] & 0xFFFF)
            full = at + e                                # where the change would end, even if the cut does not go on until then
            owner = {0x41E61: PLACE, 0x21E61: PIECE, 0x409C4: PLACE, 6050: OTHER}.get(who, PLAYER)
            if kind in (180, 181, 182):
                if row == (0xFFFF, 0xFFFF):              # as the floor says
                    continue
                if kind == 180 or owner == PIECE:        # fog and scattering are the same for both
                    what.append(({180: {PLAYER: LIGHT_PLAYER, OTHER: LIGHT_OTHER}.get(owner, LIGHT_MAP), 181: FOG, 182: SCATTER}[kind], t0, full, *row, 0, 0))
            elif kind == 199:
                what += [(k, t0, full, *row, *(tone[r][f] for r in row)) for k, f in PICTURE.items()]
            elif kind == 102:
                what.append((POINT, t0, t1, w[0], owner, 0, 0))
            elif kind == 96:
                what.append((EFFECT if w[1] < 0 else STEP, t0, t1, w[0], owner if w[1] < 0 else w[1], 0, 0))
            elif kind == 128:
                what.append((SOUND, t0, t1, w[0], w[1], owner, 0))
            elif kind == 21:
                what.append((TEXT, t0, t1, w[0], 0, 0, 0))
            elif kind in (0, 1):
                what.append((FADE_IN if kind == 0 else FADE_OUT, t0, full, 0, 0, 0, 0))
            elif kind not in (200, 196):                 # 200: less colour, 196: a flare that is off
                print('left out: event', kind, s, e, w[:3])
    # The fog's owner, 6000, is none of those whose light the scene sets: it has that of the floor
    if name == 'scn080000':
        m = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', 'm%s_00_00_00.msb' % name[3:5])))
        floor = next(p for p in m.parts if p['name'].startswith('h0010B0'))['offset']
        row = m.d[floor + m._i(floor + 0x58) + 4]
        what.append((LIGHT_FOG, 0, 1, row, row, 0, 0))
    # an effect that goes on into the next cut is one
    merged = []
    for e in sorted(what, key=lambda x: (x[1], x[0])):
        old = next((m for m in merged if e[0] == EFFECT and m[0] == EFFECT and m[3] == e[3] and abs(m[2] - e[1]) < 0.05), None)
        if old:
            old[2] = e[2]
        else:
            merged.append(list(e))
    cam = np.concatenate(cams)
    out = os.path.join(REPO, 'port', 'demake', 'data', name + '.scn')
    with open(out, 'wb') as f:
        f.write(struct.pack('<4s5I', b'DSCN', 3, len(cam), len(cuts), len(who_), len(merged)))
        f.write(np.array(starts, '<u4').tobytes())
        f.write(cam.astype('<f4').tobytes())
        f.write(np.concatenate(places).astype('<f4').tobytes())
        for e in merged:
            f.write(struct.pack('<I2f2i2f', *e))
        for w, (model, _, bones) in enumerate(who_):
            q, x = np.concatenate(turns[w]), np.concatenate(roots[w])
            for t in range(1, len(q)):
                q[t, (q[t] * q[t - 1]).sum(-1) < 0] *= -1
            moves = [b for b in range(len(bones.names)) if np.ptp(x[:, b], axis=0).max() > 1e-3]
            print(model, 'bones that move by themselves:', [bones.names[b] for b in moves], '; farthest from rest', round(float(abs(x[0, 1:] - bones.rest[1:, :3]).max()), 3))
            f.write(struct.pack('<8s2I', model.encode(), q.shape[1], len(moves)))
            f.write(x[0].astype('<f4').tobytes())        # each bone's place at its parent
            f.write(np.array(moves, '<u4').tobytes())
            f.write(x[:, moves].astype('<f4').tobytes())
            f.write(np.round(q * 32767).astype('<i2').tobytes())
    print('%s: %d pictures, cuts at %s, places %s, %d events, %.2f MB' % (out, len(cam), starts, [np.round(p[0], 2).tolist() for p in places], len(merged), os.path.getsize(out) / 1048576))


if __name__ == '__main__':
    main(sys.argv[1])
