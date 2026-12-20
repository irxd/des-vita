"""Converts a character into the engine's format (engine/chr.h): model, skeleton, animations and their events (TAE).
  port/venv/Scripts/python tools/demake/convert_chr.py players    the ten classes of a new game, for both genders -> p0m.dchr to p9f.dchr, and what they do:
                                                                            c0000.mov for all, p0.mov to p9.mov with each class's weapons
  port/venv/Scripts/python tools/demake/convert_chr.py c2000      an enemy
  port/venv/Scripts/python tools/demake/convert_chr.py o0105_1    the pieces a barrel breaks into: a bone for each, no animations
  port/venv/Scripts/python tools/demake/convert_chr.py o0301      the archstone (o0400: the sword in it), with bump and shine maps
  port/venv/Scripts/python tools/demake/convert_chr.py bows       what those with a bow hold -> bow2.dchr and bow7.dchr (named by the class) and arrow.dchr
  port/venv/Scripts/python tools/demake/convert_chr.py s9010      the stone that flies up in effects, 28 of it with a bone for each
Writes port/demake/data/<name>.dchr (.mov: animations only) (git-ignored: it holds the user's game data, never share it).
"""
import glob, os, re, struct, sys
import numpy as np
import face
from anim import Anim, Skeleton, entries, world
import objects
from convert_map import ADD, UNLIT, all_round, bone_world, flags_of, mtd_float, mtd_int, rotation, strip_to_list
from mapstats import GAME, REPO, read, sf
from params import load_bnd

MAGIC, VERSION = b'DCHR', 14
MIRROR = 128                                             # engine/map.h
VERTEX = np.dtype([('pos', '<f4', 3), ('uv', '<i2', 2), ('normal', 'i1', 4), ('color', 'u1', 4), ('bone', 'u1', 4), ('weight', 'u1', 4), ('tangent', 'i1', 4)])
PALETTE = 28
# the player's animations: general ones by number, and everything of its weapons' groups
GENERAL = [(0, 999), (1500, 1570), (1740, 1780), (2000, 2100), (6000, 6100), (6200, 6202), (6210, 6212), (6220, 6220), (6230, 6230), (6240, 6240),
           (6340, 6340), (6400, 6402), (6410, 6412), (6420, 6420), (6430, 6430), (6440, 6440), (6750, 6750), (6760, 6760), (7010, 7030), (7410, 7410), (7500, 7500), (7520, 7530), (8283, 8284), (9600, 9600)]
HEAD, HAIRDO = 6, 7                                     # numbers of parts, see engine/chr.h
CULL = 1024                                              # in a mesh's flags: its back faces do not show
DYED = 64                                                # in a mesh's flags: takes the colour of the hair
BOW, SHIELD, QUIVER = 10, 12, 42                         # two of weaponCategory; the point the arrows hang on
# How a weapon is worn: 0 a shield, on the back; 1 at the hip, the fists too; 2 a bow, on the back; 3 a long one, on the back. The animations that put it away
# and draw it go by this: measured on the PC build with eleven kinds of weapon in each hand (docs/NOTES.md, 2026-12-19)
WEAR = {BOW: 2, SHIELD: 0, 6: 3, 7: 3}
HANGS = {0: 33, 1: 31, 2: 40, 3: 38}                     # the body's point the left hand's weapon hangs on meanwhile: found by comparing pictures with the PC build
FISTS = 100300                                           # an empty hand is this weapon
PART = 8                                                 # engine/chr.h: of weapon i in place k (right hand, left hand, put away, in its scabbard at the left hip): PART + i * 4 + k


# a picture without bumps: 4 x 4 pixels of (128, 128)
FLAT = {'name': 'flat', 'w': 4, 'h': 4, 'format': next(k for k, b in sf.TPF_BC.items() if b == 1), 'mips': 1, 'data': struct.pack('<2HI', 0x8410, 0x8410, 0)}


class Out:
    human = False
    reach = 0                                                # metres the bones' places go up to, 0: 8 (ChrStats.reach)
    def __init__(self, skeleton):
        self.sk, self.tex_ids, self.tex, self.verts, self.idx, self.mesh, self.pal = skeleton, {}, [], [], [], [], []
        self.nv = self.ni = 0
        self.shown = []                                      # which part of the equipment each mesh is (0: always there)
        self.hands = [(0,) * 14] * 4                         # its three weapons and the fists, see ChrHand
        self.optional = []                                   # of each mesh: its number among the pieces that armour can cover, -1: none
        self.gear = [(0,) * 8] * 5                           # what each thing worn gives, see ChrGear
        self.arrows = 0                                      # how many it begins with
        self.mana, self.spells = (0,) * 8, []                # see ChrStats
        self.dummy = {}                                      # points on the model by number: (bone, position in its space)
        self.mtds = {e['name'].split('\\')[-1].lower(): e['data'] for e in sf.Bnd3(read(os.path.join(GAME, 'MTD', 'mtd.mtdbnd'))).entries}


def add_model(o, fl, textures, attach=None, show=None, bumps=True, hair=None):
    """attach: the skeleton bone a weapon hangs on and where on it (4x4); None: skinned to bones of the same name. show: numbers of the optional pieces
    (materials named #nn#) this character wears. bumps: False leaves out bump and shine maps (debris is lit like the map).
    hair: its colour"""
    bind = bone_world(fl)
    for d in fl.dummies:
        pos, number, parent = np.array(struct.unpack_from('>3f', d) + (1.0,)), *struct.unpack_from('>2h', d, 0x1C)
        bone = struct.unpack_from('>h', d, 0x2C)[0]
        p = bind[parent] @ pos if parent >= 0 else pos
        if attach:
            o.dummy.setdefault(number, (o.sk.names.index(attach[0]), (attach[1] @ p)[:3]))
        elif bone >= 0 and fl.bones[bone]['name'] in o.sk.names:
            o.dummy.setdefault(number, (o.sk.names.index(fl.bones[bone]['name']), (np.linalg.inv(bind[bone]) @ p)[:3]))
    for me in fl.meshes:
        m = fl.materials[me['material']]
        piece = re.match(r'#(\d\d)#', m['name'])
        name = m['mtd'].split('\\')[-1]
        if piece and show is not None and int(piece[1]) not in show or 'Wander_Ghost' in name:       # the last: an empty place
            continue
        buf = me['vbufs']['buffers'][0]
        lay = m['layouts'][buf['layout']]
        raw = np.frombuffer(buf['data'], np.uint8).reshape(-1, lay['size'])[:me['vertex_count']]
        col = lambda off, t, n: raw[:, off:off + np.dtype(t).itemsize * n].copy().view(t)
        v = np.zeros(len(raw), VERTEX)
        v['color'], v['weight'] = 255, (255, 0, 0, 0)
        for _, off, typ, sem, idx in lay['members']:
            if sem == 0: v['pos'] = col(off, '>f4', 3)
            elif sem == 2: v['bone'] = raw[:, off:off + 4]
            elif sem == 1:
                w = np.maximum(col(off, '>i2', 4), 0) / 32767
                w = np.round(w / np.maximum(w.sum(1, keepdims=True), 1e-6) * 255).astype(int)
                w[:, 0] += 255 - w.sum(1)
                v['weight'] = w
            elif sem == 3: v['normal'][:, :3] = np.round(raw[:, off:off + 3].astype(float) - 127)
            elif sem == 6: v['tangent'] = np.round(raw[:, off:off + 4].astype(float) - 127)
            elif sem == 10: v['color'] = raw[:, off:off + 4]
            elif sem == 5 and idx == 0: v['uv'] = col(off, '>i2', 2)
        file = {t['type']: t['path'].split('\\')[-1].lower().rsplit('.', 1)[0] for t in m['textures']}
        if 'FaceGen' in name or 'Ps_Hair' in name:         # no bumps, but a shine: a flat picture and any direction along the skin
            file['g_Bumpmap'] = 'flat'                       # all of the hair is lit alike, its strands and its solid top: no edge between them
            textures.setdefault('flat', FLAT)
            if 'FaceGen' in name:
                v['color'] = 255
            n = v['normal'][:, :3] / np.maximum(np.linalg.norm(v['normal'][:, :3], axis=1, keepdims=True), 1e-6)
            t = np.cross(n, [0, 1, 0]) + [1e-3, 0, 0]
            v['tangent'][:, :3], v['tangent'][:, 3] = np.round(t / np.linalg.norm(t, axis=1, keepdims=True) * 127), 127
        diffuse, maps = file.get('g_Diffuse'), [file.get(k) for k in ('g_Bumpmap', 'g_Specular')]
        if diffuse not in textures:
            print('skipped, no texture', name, diffuse)
            continue
        maps = [k if bumps and k in textures and v['tangent'].any() else None for k in maps]
        for k in (diffuse, *maps):
            if k and k not in o.tex_ids:
                o.tex_ids[k] = len(o.tex)
                o.tex.append(textures[k])
        mtd = o.mtds[name.lower()]
        power = mtd_float(mtd, 'g_DiffuseMapColor', 3) * mtd_float(mtd, 'g_DiffuseMapColorPower', 1)
        if hair is not None and 'Ps_Hair' in name:
            power = mtd_float(mtd, 'g_DiffuseMapColor', 3) * hair      # without its 'power': one of them says 0.5 and is as bright as the rest on the PC build
            power = power * 0.5                              # measured against the PC build: as bright as the skin beside it
        if name.startswith('C[Dn]') and hair is None and o.human:
            power = power * 0.4                              # a small piece at the belt of every coat; measured, too
        v['color'][:, :3] = np.round(np.minimum(v['color'][:, :3] * power, 255))
        used = np.unique(v['bone'][v['weight'] > 0])
        first = len(o.pal)
        if attach:
            if len(used) > 1:                                # a bow's string and arms: stay as they are
                print('a weapon with several bones is taken as stiff')
            b = attach[1] @ bind[me['bone_indices'][used[0]]]
            r = np.linalg.inv(b[:3, :3])                     # directions: scaled the other way, then back to length 1
            v['pos'] = v['pos'] @ b[:3, :3].T + b[:3, 3]
            for k in ('normal', 'tangent'):
                d = v[k][:, :3] @ r
                v[k][:, :3] = np.round(d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6) * 127)
            o.pal.append((o.sk.names.index(attach[0]), np.eye(4)))
            v['bone'] = 0
        else:
            new = np.zeros(256, np.uint8)
            for i, u in enumerate(used):
                f = me['bone_indices'][u]
                k = fl.bones[f]['name']
                while k not in o.sk.names:                   # helper bones of the model follow their parent
                    f = struct.unpack_from('>h', fl.bones[f]['raw'], 28)[0]
                    k = fl.bones[f]['name']
                new[u] = i
                at, rest = o.sk.names.index(k), np.linalg.inv(bind[f])
                if o.human:                              # a woman's neck rests 0.7 mm elsewhere in the face's file than in the body's: one for both, or a gap opens between them
                    rest = next((r for b, r in o.pal if b == at and abs(r - rest).max() < .001), rest)
                o.pal.append((at, rest))
            v['bone'] = new[v['bone']]
        if len(o.pal) - first > PALETTE:
            raise ValueError('too many bones in one mesh')
        tri = strip_to_list(me['indices']).reshape(-1)
        o.mesh.append((o.ni, len(tri), o.tex_ids[diffuse], flags_of(name) | (CULL if me['raw'][2] else 0), first, len(o.pal) - first, *(o.tex_ids[k] if k else -1 for k in maps),
                       mtd_float(mtd, 'g_SpecularMapColorPower', 1)[0] / (1 if 'Ps_Hair' in name else max(mtd_float(mtd, 'g_DiffuseMapColorPower', 1)[0], 0.01)), mtd_float(mtd, 'g_SpecularPower', 1)[0]))
        o.optional.append(int(piece[1]) if piece else -1)
        o.verts.append(v)
        o.idx.append((tri + o.nv).astype('<u2'))
        o.nv += len(v)
        o.ni += len(tri)


def part(name):
    """-> models and textures of a PARTS file"""
    es = sf.Bnd3(read(os.path.join(GAME, 'PARTS', name + '.partsbnd'))).entries
    tex = {t['name'].lower(): t for e in es if e['name'].lower().endswith('.tpf') for t in sf.Tpf(e['data']).textures}
    return {e['name'].replace('/', '\\').split('\\')[-1].lower()[:-6]: sf.Flver0(e['data']) for e in es if e['name'].lower().endswith('.flver')}, tex


def named_points(o, events, fl, weapon=(), extra=()):
    """The points where effects of the animations' events begin: [(number, bone, 3x4 from it)]; -1 is the root, which needs none. weapon: more of them, as
    (number, (bone's name, 4x4))"""
    want, many = set(extra), set()
    for ev in events.values():
        for kind, _, _, w in ev:
            if kind in (96, 100, 112, 116):
                want.add(w[1])
            elif kind == 118:
                want |= {w[1] & 0xFFFF, w[2] >> 16}
            elif kind == 120:
                many.add(w[4])                           # all that have this number: any of them will do
    have = dict(weapon)
    for d in fl.dummies:
        n = struct.unpack_from('>h', d, 0x1C)[0]
        if n in want and n not in have:
            b, m = point(fl, n)
            have[n] = (b, m)
    out = [(n, *have[n]) for n in sorted(have) if n in want]
    out += [(n, *point(fl, n, d=d)) for d in fl.dummies for n in struct.unpack_from('>h', d, 0x1C) if n in many]
    return [(n, o.sk.names.index(b), m[:3]) for n, b, m in out if b in o.sk.names]


def borrowed(data):
    """TAE: the events of some animations go with the movement of another one -> {animation: the one that moves}"""
    count, table = struct.unpack_from('>2I', data, 0x54)
    out = {}
    for i in range(count):
        aid, at = struct.unpack_from('>2I', data, table + 16 * i)
        use, other = struct.unpack_from('>2I', data, struct.unpack_from('>I', data, at + 24)[0] + 20)
        if use == 0x10000:
            out[aid] = other
    return out


def tae(data):
    """-> {animation id: [(type, start, end, 8 words)]}; layout read off the files: docs/NOTES.md"""
    count, table = struct.unpack_from('>2I', data, 0x54)
    out = {}
    for i in range(count):
        aid, at = struct.unpack_from('>2I', data, table + 16 * i)
        n, first = struct.unpack_from('>2I', data, at)
        ev = []
        for k in range(n):
            s, e, p, _ = struct.unpack_from('>4I', data, first + 16 * k)
            kind, q = struct.unpack_from('>2I', data, p)
            w = data[q:q + 32].ljust(32, b'\0')
            ev.append((kind, struct.unpack_from('>f', data, s)[0], struct.unpack_from('>f', data, e)[0], struct.unpack('>8i', w)))
        out[aid] = sorted(ev, key=lambda x: x[1])
    return out


def stands_for(data):
    """TAE: entries that are another one altogether, its movement and events -> {animation: that one}"""
    count, table = struct.unpack_from('>2I', data, 0x54)
    out = {}
    for i in range(count):
        aid, at = struct.unpack_from('>2I', data, table + 16 * i)
        other, more = struct.unpack_from('>2I', data, struct.unpack_from('>I', data, at + 24)[0] + 20)
        if other and not more:
            out[aid] = other
    return out


def pack_anim(a, rest, reach=8):
    """flags per bone (1 fixed, 2 moving rotation; 4 fixed, 8 moving position; 0: as at rest), root, fixed then moving 16-bit numbers"""
    n = len(rest)
    p = np.tile(rest, (len(a.poses), 1, 1))
    p[:, a.bones] = a.poses
    if len(p) > 1:                                       # neighbouring poses on the same half of the rotations, for blending
        for t in range(1, len(p)):
            flip = (p[t, :, 3:7] * p[t - 1, :, 3:7]).sum(-1) < 0
            p[t, flip, 3:7] *= -1
    q = np.round(p[..., 3:7] / np.linalg.norm(p[..., 3:7], axis=-1, keepdims=True) * 32767).astype(int)
    if abs(p[..., :3]).max() > reach - 0.01:
        print('position out of range', abs(p[..., :3]).max())
    x = np.clip(np.round(p[..., :3] * (32768 / reach)), -32767, 32767).astype(int)
    rq, rx = np.round(rest[:, 3:7] * 32767).astype(int), np.round(rest[:, :3] * (32768 / reach)).astype(int)
    flags, fixed, moving = np.zeros(n, np.uint8), [], []
    for b in range(n):
        for v, r, bit in ((q, rq, 1), (x, rx, 4)):
            if np.ptp(v[:, b], axis=0).max() > 2:
                flags[b] |= 2 * bit
                moving.append(v[:, b])
            elif abs(v[0, b] - r[b]).max() > 1:
                flags[b] |= bit
                fixed.append(v[0, b])
    t = np.linspace(0, 1, len(p)) if len(p) > 1 else np.zeros(1)
    root = a.root if a.root is not None else np.zeros((2, 4))
    root = np.stack([np.interp(t, np.linspace(0, 1, len(root)), root[:, k]) for k in range(4)], 1)
    mv = np.concatenate(moving, 1) if moving else np.zeros((len(p), 0), int)
    fx = np.concatenate(fixed) if fixed else np.zeros(0, int)
    d = flags.tobytes() + b'\0' * (-n % 4) + root.astype('<f4').tobytes() + fx.astype('<i2').tobytes() + mv.astype('<i2').tobytes()
    return d + b'\0' * (-len(d) % 4), mv.shape[1]


def graph(row, x):
    """CalcCorrectGraph: a value in stages, each bent by its exponent"""
    for i in range(4):
        a, b = row['stageMaxVal%d' % i], row['stageMaxVal%d' % (i + 1)]
        if x <= b:
            f, e = (x - a) / (b - a), row['adjPt_maxGrowVal%d' % i]
            f = f ** e if e > 0 else 1 - (1 - f) ** -e
            return row['stageMaxGrowVal%d' % i] + f * (row['stageMaxGrowVal%d' % (i + 1)] - row['stageMaxGrowVal%d' % i])
    return row['stageMaxGrowVal4']


STUCK = 330                                              # the effect of an arrow or bolt in a wall


def attacks(o, P, kind, variation, weapon=None, muzzle=None, rate=lambda k: 1, far=1):
    """What each attack event can hit with: BehaviorParam (by the event's number) -> AtkParam, or a Bullet that has one.
    muzzle: the point each shot starts from, by the event's number. far: how much further a bow shoots"""
    table, out = P['AtkParam_' + kind][1], []
    for r in P['BehaviorParam'][1].values():
        shot = P['Bullet'][1].get(r['bulletParamId']) if r['refType'] == 1 else None
        a = table.get(shot['atkId_Bullet'] if shot else r['atkParamId'])
        if r['variationId'] != variation or r['refType'] > 1 or a is None:
            continue
        hits = []
        for i in range(4):
            p, q, size = a['hit%d_DmyPoly1' % i], a['hit%d_DmyPoly2' % i], a['hit%d_Radius' % i]
            if p in o.dummy and size > 0 and a['hit%d_hitType' % i] != 2:        # type 2 only touches walls, it seems
                hits.append((*o.dummy[p], *o.dummy[q if q in o.dummy else p], size))
        if shot:
            p = (muzzle or {}).get(r['behaviorJudgeId'])
            p = p if p in o.dummy else 51                    # 51: the right hand
            hits = [(*o.dummy[p], *o.dummy[p], shot['hitRadius'])] if p in o.dummy else []
            if weapon:                                   # where it starts is in engine/game.c
                hits = [(0, (0, 0, 0), 0, (0, 0, 0), shot['hitRadius'])]
        phys, stam, armour = a['atkPhys'] * rate('physicsAttackPowerRate'), a['atkStam'] * rate('staminaAttackRate'), a['atkSuperArmor']
        if weapon:
            phys, stam, armour = weapon['phys'] * a['atkPhysCorrection'], weapon['stam'] * a['atkStamCorrection'], weapon['armour'] * a['atkSuperArmorCorrection']
        out.append((r['behaviorJudgeId'], phys, a['dmgLevel'], r['stamina'], stam, a['knockbackVellocity'], a['knocbackContTime'],
                    a['knockbackDecTime'], hits,
                    (shot['initVellocity'], shot['gravityInRange'], shot['dist'] * far, shot['life'], shot['accelInRange'], shot['maxVellocity'],
                     shot['gravityOutRange'], shot['accelOutRange'], shot['minVellocity'], shot['sfxId_Hit'] == STUCK) if shot else (0,) * 10,
                    (a['atkObj'], 1 + a['guardCutCancelRate'] / 100, a['disableGuard'] | int(a['guardAtkRate']) << 16, armour), (0,) * 7))
    return sorted(out, key=lambda x: x[0])


SPELL = 90000                                            # + k: what the k-th spell's shot does, in the list of attacks
# The animations of a spell: what it starts with, a part that can follow (only miracles have it), the casting itself. Seen on the PC build; what in
# the files chooses them is not known
CAST = {1000: (6210, 0, 6410), 1001: (6212, 0, 6412), 1015: (6230, 0, 6430), 2010: (6240, 6340, 6440), 2011: (6240, 6340, 6440)}


def magic(P, who, tool):
    """The spells a class begins with, for the catalyst or talisman in its hand -> [numbers of ChrStats.spell], [attacks]. The damage (151 and 110 on the
    first soldier) and what Heal gives (366) are the PC build's to the point"""
    G, spells, shots = P['CalcCorrectGraph'][1], [], []
    for i in (who['equip_Spell_01'], who['equip_Spell_02']):
        if i <= 0:
            continue
        r, good = P['BehaviorParam'][1][i], 1 + tool['correctFaith' if tool['enableMiracle'] else 'correctMagic'] / 100 * graph(G[tool['correctType']], who['baseFai' if tool['enableMiracle'] else 'baseMag']) / 100
        heal = lasts = fire = 0
        if r['refType'] == 1:
            b = P['Bullet'][1][r['bulletParamId']]
            a = P['AtkParam_Pc'][1][b['atkId_Bullet']]
            shots.append((SPELL + len(spells), 0, a['dmgLevel'], 0, a['atkStam'], a['knockbackVellocity'], a['knocbackContTime'], a['knockbackDecTime'], [(0, (0, 0, 0), 0, (0, 0, 0), b['hitRadius'])],
                          (b['initVellocity'], b['gravityInRange'], b['dist'], b['life'], b['accelInRange'], b['maxVellocity'], b['gravityOutRange'], b['accelOutRange'], b['minVellocity'], 0),
                          (a['atkObj'], 1 + a['guardCutCancelRate'] / 100, a['disableGuard'], a['atkSuperArmor']),
                          (a['atkMag'] * good, a['atkFire'] * good, b['homingAngle'], b['homingBeginDist'], b['sfxId_Bullet'], b['sfxId_Hit'], b['Material_AttackMaterial'])))
        else:
            e = P['SpEffectParam'][1][r['spEffectId']]
            heal, lasts, fire = -e['changeHpPoint'] * good, max(0, e['effectEndurance']), e['fireDamageCutRate'] if e['effectEndurance'] > 0 else 0
        spells.append((i, r['mp'], *CAST[i], r['sfxVariationId'], int(heal), lasts, fire))
    return spells, shots


def point(fl, number, local=True, d=None):
    """A numbered point of the body model c0000.flver: (bone, 4x4 from it); x = up x forward. The sword hangs on 20, the shield on 23, the
    scabbard on 30: these give the matrices captured on the PC build to 0.001. local=False: from the model instead"""
    d = d or next(d for d in fl.dummies if struct.unpack_from('>h', d, 0x1C)[0] == number)
    bone, f, u = struct.unpack_from('>h', d, 0x2C)[0], np.array(struct.unpack_from('>3f', d, 0x10)), np.array(struct.unpack_from('>3f', d, 0x20))
    m = np.eye(4)
    m[:3] = np.stack([np.cross(u, f), u, f, struct.unpack_from('>3f', d)], 1)
    return fl.bones[bone]['name'], np.linalg.inv(bone_world(fl)[bone]) @ m if local else m


CLASSES = range(1000, 1010)                              # CharaInitParam: Soldier, Knight, Hunter, Priest, Magician, Wanderer, Barbarian, Thief, Temple Knight, Royalty


class Moves:
    """the player's animations and events by <group * 10000 + number>. An entry can stand for another one, or only borrow its movement"""
    def __init__(self):
        self.hkx, self.ev, self.same, self.lend = {}, {}, {}, {}
        for i in range(5):
            for n, d in entries('c0000', 'c0000_a%dx.anibnd' % i).items():
                m = re.match(r'a(\d+)_(\d+)\.hkx$', n)
                if m and len(d) > 64:
                    self.hkx[int(m[1]) * 10000 + int(m[2])] = d
        for n, d in entries('c0000', 'c0000.anibnd').items():
            m = re.match(r'a(\d+)\.tae$', n)
            if not m:
                continue
            g = int(m[1]) * 10000
            for k, ev in tae(d).items():
                self.ev[g + k] = ev
            for k, o in borrowed(d).items():
                self.lend[g + k] = o
            for k, o in stands_for(d).items():
                self.same[g + k] = o

    def get(self, k, depth=0):
        """-> (movement, events) or None"""
        if k in self.same and depth < 5:
            return self.get(self.same[k], depth + 1)
        d = self.hkx.get(k) or self.hkx.get(self.lend.get(k))
        return (d, self.ev.get(k, [])) if d else None

    def group(self, g, keep=lambda n: True):
        ids = {k for k in (*self.hkx, *self.ev) if k // 10000 == g and keep(k % 10000)}
        return {k % 10000: self.get(k) for k in sorted(ids) if self.get(k)}


SKIN = [n % s for s in 'mf' for n in ('fc_%s_face', 'bd_%s_body')]      # follow the colour of the face
HAIR = {('f', 5): 8}                                     # the PC build shows this one for the women's 5; how the game gets there is not known


def outfit(number, sex, armour=True, far=''):
    """-> Out with the body: the armour of a class, the face, hair and skin the original's character creation begins with. far: '_l' for the
    disc's own versions with half the triangles"""
    sk = Skeleton(entries('c0000', 'c0000.anibnd')['skeleton.hkx'])
    o, P = Out(sk), load_bnd('GAMEPARAM/gameparamna.parambnd')
    o.human = True
    who, arm, looks = P['CharaInitParam'][1][number], P['EquipParamProtector'][1], P['FaceGenParam'][1][face.DEFAULT[sex]]
    worn = [arm[who['equip_' + s]] for s in ('Helm', 'Armer', 'Gaunt', 'Leg')]
    covers = [{k for k in range(64) if armour and a.get('invisibleFlag%02d' % k)} for a in worn]
    can = [i for i, a in enumerate(worn) if armour and a['equipModelId']]         # what can be taken off: head, body, arms, legs

    def wear(at, which, only=None):
        """the meshes from number at on are this part. The upper 16 bits: a bit for each way to be undressed (1 without the helmet, 2 without
        the armour, 4 the gloves, 8 the leggings) in which it is not seen. only: (piece, 1 if it is the skin under it)"""
        for i in range(at, len(o.mesh)):
            gone = 0
            for bare in range(16):
                under = set().union(*(covers[k] for k in range(4) if not bare >> k & 1))
                if o.optional[i] in under or only and (bare >> only[0] & 1) != only[1]:
                    gone |= 1 << bare
            o.shown.append(which | gone << 16)
    head, head_tex, tint = face.head(looks)
    skin = {t['name'].lower(): t for t in sf.Tpf(read(os.path.join(GAME, 'PARTS', 'common_body.tpf'))).textures}
    for n in SKIN:                                       # the back of a woman's head has the men's picture
        skin[n] = face.tinted(skin[n], tint)
    kinds = ('hd', 'bd', 'am', 'lg')
    parts = [(part('%s_%s_%04d%s' % (pre, sex, a['equipModelId'] if armour else 0, far)), (i, 0) if i in can else None) for i, (pre, a) in enumerate(zip(kinds, worn))]
    parts += [(part('%s_%s_0000%s' % (kinds[i], sex, far)), (i, 1)) for i in can]      # the skin under it
    for (_, tex), _ in parts:                            # some sleeves use the coat's
        skin.update(tex)
    for (models, _), only in parts:
        for fl in models.values():
            at = len(o.mesh)
            add_model(o, fl, skin)
            wear(at, 0, only)
    for fl in part('fc_%s_0000' % sex)[0].values():
        at = len(o.mesh)
        add_model(o, fl, skin)
        wear(at, 0)
    at = len(o.mesh)
    add_model(o, head, head_tex)
    wear(at, HEAD)
    models, tex = part('hr_%s_%04d' % (sex, HAIR.get((sex, looks['hairStyle']), looks['hairStyle'])))
    for fl in models.values():
        at = len(o.mesh)
        add_model(o, fl, tex, hair=np.array([looks['hairColor_%s ' % c] for c in 'RGB']) / 255)
        wear(at, HAIRDO)
    return o, P, who, worn


def hairdo(sex, model):
    """hair alone, for whoever wants another: white, its meshes marked if they take the colour, and as parts (1 + number) that a helmet can cover"""
    o = Out(Skeleton(entries('c0000', 'c0000.anibnd')['skeleton.hkx']))
    o.human = True
    models, tex = part('hr_%s_%04d' % (sex, model))
    for fl in models.values():
        for m in fl.materials:
            at = len(o.mesh)
            fl_ = type('One', (), {'bones': fl.bones, 'dummies': [], 'materials': fl.materials, 'meshes': [me for me in fl.meshes if fl.materials[me['material']] is m]})
            add_model(o, fl_, tex, hair=np.ones(3))
            piece = re.match(r'#(\d\d)#', m['name'])
            o.mesh[at:] = [(*k[:3], k[3] | (DYED if 'ps_hair' in m['mtd'].lower() else 0), *k[4:]) for k in o.mesh[at:]]
            o.shown += [1 + int(piece[1]) if piece else 0] * (len(o.mesh) - at)
    o.attacks, o.points, o.stats = [], [], (0,) * 19
    return o


def player(number, sex, moves):
    """the body with everything it can hold: each of its three weapons in every place it can be, and what it does in the right hand, in both and in the left"""
    o, P, who, worn = outfit(number, sex)
    sk, wep = o.sk, P['EquipParamWeapon'][1]
    body = sf.Flver0(entries('c0000', 'c0000.chrbnd')['c0000.flver'])
    items = held(P, number - CLASSES[0])
    own, strikes, tips = dict(o.dummy), {}, {}

    def put(i, place, number, case=None, weapon=True):       # -> the numbered points of the weapon, as seen from the body's bone it hangs on
        w, start = items[i], len(o.mesh)
        n = 'wp_a_%04d' % w['equipModelId']
        models, tex = part(n)
        o.dummy = dict(own)                              # each strikes with its own points
        if w['weaponCategory'] != BOW:                   # that one bends: bows()
            add_model(o, models[n], tex, point(body, number))
        if case and n + '_1' in models:                  # the scabbard
            add_model(o, models[n + '_1'], tex, point(body, case))
        o.shown += [0] * (start - len(o.shown)) + [PART + i * 4 + place] * (len(o.mesh) - start)
        bone, at = point(body, number)
        return dict(o.dummy), [(k, (bone, at @ point(models[n], k, False)[1])) for k in (struct.unpack_from('>h', d, 0x1C)[0] for d in models[n].dummies)]
    for i, w in enumerate(items):
        shield = w['weaponCategory'] == SHIELD
        strikes[i, 0], tips[i, 0] = put(i, 0, 20, 30)
        strikes[i, 1], tips[i, 1] = put(i, 1, 23 if shield else 21, 31)
        if i < 3:
            wear = WEAR.get(w['weaponCategory'], 1)
            put(i, 2, HANGS[wear], HANGS[wear])
    put(0, 3, 30, 30)                                    # the sword in its scabbard: scenes
    arrow = wep.get(who['equip_Arrow'])
    if arrow:
        o.arrows = who['arrowNum']
        models, tex = part('wp_a_%04d' % arrow['equipModelId'])
        for n in sorted(models):
            add_model(o, models[n], tex, point(body, QUIVER))
    d = next(d for d in body.dummies if struct.unpack_from('>h', d, 0x1C)[0] == 131)      # the parry: a point in the air before the chest
    root = [b['name'] for b in body.bones].index(sk.names[0])
    for s in strikes.values():
        s[131] = (0, (np.linalg.inv(bone_world(body)[root]) @ (*struct.unpack_from('>3f', d), 1))[:3])
    stat, G = {k: who['base' + k] for k in ('Vit', 'End', 'Str', 'Dex')}, P['CalcCorrectGraph'][1]
    o.attacks = []
    for i, w in enumerate(items):
        for use in (0, 1, 2):                            # right hand, both, left. With both hands strength counts half as much again: gives the PC build's damage to the point
            o.dummy = strikes[i, int(use == 2)]
            g = G[w['correctType']]
            phys = w['attackBasePhysics'] * (1 + w['correctStrength'] / 100 * graph(g, stat['Str'] * (1.5 if use == 1 else 1)) / 100 + w['correctAgility'] / 100 * graph(g, stat['Dex']) / 100)
            move, w_, far = w['behaviorVariationId'], w, 1
            if w['weaponCategory'] == BOW:               # what hits is the arrow: its strength grows as the bow's does. 62 on the first soldier, as on the PC build
                phys *= (w['attackBasePhysics'] + arrow['attackBasePhysics']) / w['attackBasePhysics']
                move, w_, far = arrow['behaviorVariationId'], arrow, 1 + w['bowDistRate'] / 100
            o.attacks += [((i * 3 + use) * 1000 + a[0], *a[1:]) for a in attacks(o, P, 'Pc', move, {'phys': phys, 'stam': w_['attackBaseStamina'], 'armour': w_['attackSuperArmor']}, far=far)]
    # each piece rounded down: gives every hit measured on the PC build
    o.stats = (int(graph(G[100], stat['Vit'])), 71 + 2 * stat['End'],  # stamina: 91 at 10 and 93 at 11 on the PC build; the curve is not known
               *(sum(a['defensePhysics'] * (100 + a['defense' + way]) // 100 for a in worn) for way in ('Slash', 'Blow', 'Thrust')),
               0, 0, 0.4, 1.5, 720, 0, 0, 0, 0, 0, 0, 0, burden(P, who), worn[1]['defenseMaterialSfx'])       # how it guards: see hands
    mp = int(graph(G[101], who['baseWil']))                 # 106 and 73 on the PC build; Royalty 97, with the catalyst in hand 116, and begin with less
    can = 29 + who['baseEnd']
    def gives(thing, k, none):
        e = P['SpEffectParam'][1].get(P['BehaviorParam'][1].get(thing.get('residentSpEffectBehaviorId', thing.get('behaviorId', -1)), {}).get('spEffectId'))
        return e[k] if e else none
    o.gear = [(*(a['defensePhysics'] * (100 + a['defense' + way]) // 100 for way in ('Slash', 'Blow', 'Thrust')), a['defenseMagic'], a['defenseFire'],
               a['weight'] / can, gives(a, 'maxMpRate', 1), 0) for a in worn]
    ring = P['EquipParamAccessory'][1].get(who['equip_Accessory01'])
    back = int(ring is not None and gives(ring, 'stateInfo', 0) == 67)      # the ring: a point every 4 seconds
    o.gear.append((0, 0, 0, 0, 0, ring['weight'] / can if ring else 0, 1, back / 4))
    o.mana = mp, 0, 0, back / 4, sum(a['defenseMagic'] for a in worn), sum(a['defenseFire'] for a in worn), 0, 0
    o.hands = [(*(w[k] / 100 for k in ('physGuardCutRate', 'staminaGuardDef', 'guardKnockbackCutRate')), w['guardBaseRepel'], w['magGuardCutRate'] / 100, w['fireGuardCutRate'] / 100,
                w['weight'] / can, gives(w, 'maxMpRate', 1), w['wepmotionCategory'], w['wepmotionOneHandId'], w['wepmotionBothHandId'] if w['bothHandEquipable'] else 0,
                WEAR.get(w['weaponCategory'], 1), w['enableGuard'] | w['enableParry'] << 1 | (w['enableMagic'] | w['enableMiracle']) << 2 | (w['weaponCategory'] == BOW) << 3, 0) for w in items]
    if who['equip_Spell_01'] > 0:
        o.spells, shots = magic(P, who, items[1])
        o.attacks += shots
    print('mana', o.mana, o.spells)
    events = {k: v[1] for k, v in {**general(moves), **armed(items, moves)}.items()}
    o.points = named_points(o, events, body, (), (20, 21, 23, 24, 31, 33, 40))       # 20, 21, 24, 40: a bow in the right hand, in the left, an arrow, the bow on the back; 31: the light a scene gives the player
    for (i, side), tip in tips.items():                  # those of the weapons: 1000 more for each weapon and hand
        mine = {k for k, _ in tip}
        o.points += [(n + 1000 * (1 + i * 2 + side), b, m) for n, b, m in named_points(o, events, body, tip) if n in mine]
    return o


GHOSTS = {'g0': 3000, 'g1': 3001}                        # CharaInitParam: who the phantoms were (the maps' c0000)


def ghost(name):
    """a phantom: the body in its armour, its weapons in its hands, standing (0) and running (500). Nothing solid: every surface adds two pictures of wisps
    (common_ghost.tpf), as dark as ps_ghost_param_wander.mtd says. Seen on the PC build (docs/NOTES.md, 2026-12-19)"""
    number = GHOSTS[name]
    o, P, who, _ = outfit(number, 'm', far='_l')            # on the Vita the full ones cost up to 4 ms a frame
    body, wep = sf.Flver0(entries('c0000', 'c0000.chrbnd')['c0000.flver']), P['EquipParamWeapon'][1]
    for k, at in (('equip_Wep_Right', 20), ('equip_Wep_Left', 23)):
        n = 'wp_a_%04d' % wep[who[k]]['equipModelId']
        models, tex = part(n)
        add_model(o, models[n], tex, point(body, at))
    o.shown += [0] * (len(o.mesh) - len(o.shown))
    wisps = {t['name'].lower(): t for t in sf.Tpf(read(os.path.join(GAME, 'PARTS', 'common_ghost.tpf'))).textures}
    mtd = next(d for n, d in o.mtds.items() if n == 'ps_ghost_param_wander.mtd')
    colour = mtd_float(mtd, 'g_GhostTexColor', 4)
    for v in o.verts:
        v['color'] = [*(round(float(c) * 255) for c in colour[:3]), 255]
    seen = [m for m, s in zip(o.mesh, o.shown) if not s >> 16 & 1]      # bit 0 of the upper half: hidden under what it wears
    o.mesh = [(*m[:2], k, ADD | UNLIT, *m[4:6], -1, -1, 0, 0) for m in seen for k in (0, 1)]
    o.tex, o.shown = [wisps['ghost_512x512_%d' % k] for k in (1, 2)], [0] * len(o.mesh)
    o.attacks, o.points, o.stats = [], [], (1, 1, 0, 0, 0, 0, 0, 0.4, 1.5, 720, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    moves = Moves()
    both = {k: moves.get(k) for k in (0, 500)}
    return name, o, {k: v[0] for k, v in both.items()}, {k: [] for k in both}


def burden(P, who):
    """the part of what it can wear and hold that it does (MoveParam has slower movements for more than half)"""
    kinds = {'EquipParamWeapon': ('Wep_Right', 'Subwep_Right', 'Wep_Left', 'Subwep_Left'), 'EquipParamProtector': ('Helm', 'Armer', 'Gaunt', 'Leg')}
    return sum(P[t][1][who['equip_' + n]]['weight'] for t, names in kinds.items() for n in names if who['equip_' + n] in P[t][1]) / (29 + who['baseEnd']) \
        + (P['EquipParamAccessory'][1].get(who['equip_Accessory01']) or {'weight': 0})['weight'] / (29 + who['baseEnd'])


def weapons(P, k):
    who, wep = P['CharaInitParam'][1][CLASSES[k]], P['EquipParamWeapon'][1]
    return [wep[who[s]] for s in ('equip_Wep_Right', 'equip_Subwep_Right')], wep[who['equip_Wep_Left']]


def held(P, k):
    """what class k's hands can hold: the right hand's two weapons, the left one's, the fists"""
    right, left = weapons(P, k)
    return [*right, left, P['EquipParamWeapon'][1][FISTS]]


def groups_of(items):
    """the animation groups of some weapons: their blows; how one stands and moves with them in both hands and, for long ones, in one"""
    return sorted({g for w in items for g in (w['wepmotionCategory'], w['wepmotionOneHandId'], w['wepmotionBothHandId'] if w['bothHandEquipable'] else 0) if g})


def weapon_groups():
    P = load_bnd('GAMEPARAM/gameparamna.parambnd')
    return groups_of([w for k in range(len(CLASSES)) for w in held(P, k)])


def general(moves): return moves.group(0, lambda n: any(a <= n <= b for a, b in GENERAL))
def armed(items, moves): return {g * 10000 + n: v for g in groups_of(items) for n, v in moves.group(g).items()}


def players(only=None):
    """all of them, or one part: 'moves', 'p0' to 'p9', 'faces'"""
    moves = Moves()
    P = load_bnd('GAMEPARAM/gameparamna.parambnd')
    sk = Skeleton(entries('c0000', 'c0000.anibnd')['skeleton.hkx'])
    def movement(name, m):
        heads, evs, blob, na, ne = packed({k: v[0] for k, v in m.items()}, {k: v[1] for k, v in m.items()}, sk)
        with open(os.path.join(REPO, 'port', 'demake', 'data', name + '.mov'), 'wb') as f:
            f.write(b'DMOV' + struct.pack('<5I', 1, len(sk.rest), na, ne, len(blob)) + heads + evs + blob)
        print('%s.mov: %d animations, %d events, %.1f MB' % (name, na, ne, len(blob) / 1048576))
    all_ = general(moves) if only in (None, 'moves') else {}
    if all_:
        movement('c0000', all_)
    # for "Create Profile": how everyone stands, 0 for the face and 1 to 10 for the classes; long weapons have their own way
        movement('stand', {0: all_[0], **{1 + k: moves.get(10000 * held(P, k)[0]['wepmotionOneHandId']) or all_[0] for k in range(len(CLASSES))}})
    for k, number in enumerate(CLASSES):
        if only not in (None, 'p%d' % k):
            continue
        movement('p%d' % k, armed(held(P, k), moves))
        for sex in 'mf':
            write('p%d%s' % (k, sex), player(number, sex, moves), {}, {})
    for sex in 'mf' if only in (None, 'faces') else '':  # for the picture of the face: nothing on
        o = outfit(1006, sex, False)[0]
        o.attacks, o.points, o.stats = [], [], (0,) * 19
        write('face_' + sex, o, {}, {})


NPC = {'c6050': 605000, 'c2000': 200000, 'c2010': 201000, 'c2010b': 201001, 'c2020': 202001, 'c1030': 103000}      # the tutorial's, NpcParam


def npc_name(model, who, npc):
    """The file that fits an enemy: those that differ only in their scripts share one"""
    same = lambda i: all(npc[i][k] == npc[who][k] for k in npc[who] if k in ('behaviorVariationId', 'animIdOffset', 'hp') or k.startswith('modelDispMask'))
    return next((n for n, i in NPC.items() if n[:5] == model and same(i)), model)


LAMP = 7                                                 # engine/chr.h PART_LAMP: goes out when it dies
GLOW = 2.0                                               # how much stronger the original shows it: the brightest of a visor's slits are (65, 219, 255) there (PC build, 2026-12-19)


def lamps(o, events):
    """What shines on it as it stands (event 100): an effect that hangs a small model of its own on a point, such as the slits of a knight's visor"""
    from ffx import Effect, load_bank
    bank = load_bank('m08', 'commoneffects', 'commonresources')

    def models(params):
        for t, v in params:
            if t in (31, 32) and v[0]:
                if v[0] == 3:                                # (35: the model), its sizes, its colour
                    p = [x for _, x in v[1]]
                    yield p[0], next(x for k, x in v[1] if k == 17)[0][1]
                yield from models(v[1])
    for kind, _, _, w in events.get(0, []):
        f = 'f%07d.ffx' % w[0]
        if kind != 100 or f not in bank:
            continue
        for number, colour in models(Effect(bank[f]).params):
            b, m = next((b, m) for n, b, m in o.points if n == w[1])
            fl, start, at = sf.Flver0(bank['s%d.flver' % number]), len(o.mesh), np.vstack([np.asarray(m), [0, 0, 0, 1]])
            pictures = {t['path'].split('\\')[-1].lower().rsplit('.', 1)[0] for x in fl.materials for t in x['textures']}
            add_model(o, fl, {t['name'].lower(): t for n in pictures for t in sf.Tpf(bank[n + '.tpf']).textures}, (o.sk.names[b], at), bumps=False)
            for i in range(start, len(o.mesh)):
                o.verts[i]['color'][:, :3] = np.round(np.minimum(o.verts[i]['color'][:, :3] * np.array(colour[:3]) * (o.verts[i]['color'][:, 3:] / 255 * GLOW), 255))      # added light: as strong as its alpha says
                o.mesh[i] = (*o.mesh[i][:3], ADD | UNLIT, *o.mesh[i][4:])
            o.shown += [0] * (start - len(o.shown)) + [LAMP] * (len(o.mesh) - start)
            print('lamp', number, [round(x, 2) for x in colour], len(o.mesh) - start, 'meshes')


def enemy(name):
    P = load_bnd('GAMEPARAM/gameparamna.parambnd')
    who, kind = P['NpcParam'][1][NPC[name]], name
    name = name[:5]
    es = entries(name, name + '.chrbnd')
    ani = entries(name, name + '.anibnd')
    o = Out(Skeleton(ani['skeleton.hkx']))
    tex = {t['name'].lower(): t for t in sf.Tpf(es[name + '.tpf']).textures}
    fl = sf.Flver0(es[name + '.flver'])
    if name == 'c6050':                                      # its head's own pictures lie with the map's
        for f in sorted(glob.glob(os.path.join(GAME, 'MAP', 'M08', '*.tpf'))):
            tex.update({t['name'].lower(): t for t in sf.Tpf(read(f)).textures if 'dragondemon' in t['name'].lower()})
        tex.setdefault('c1020_dragondemon_face_n', FLAT)     # this one is nowhere
        for k, t in tex.items():                             # shine and bumps at half the size are plenty
            if re.search('_[sn]$', k) and t['w'] > 1024:
                first = t['w'] * t['h'] // (2 if sf.TPF_BC.get(t['format']) == 1 else 1)
                t.update(w=t['w'] // 2, h=t['h'] // 2, mips=max((t['mips'] or 16) - 1, 1), data=t['data'][first:])
    add_model(o, fl, tex, show={i for i in range(16) if who['modelDispMask%d' % i]})
    anims = {int(n[4:-4]): d for n, d in ani.items() if re.match(r'a00_\d+\.hkx$', n) and len(d) > 64}
    events, group = tae(next(d for n, d in ani.items() if n.endswith('.tae'))), who['animIdOffset']
    if name == 'c6050':                                      # in the tutorial it only stands there, its own way (10000: named by its place in the MSB); the
        anims, events, muzzle, o.reach = {0: ani['a01_0000.hkx']}, {0: events.get(10000, [])}, {}, 64       # scene brings its own movement
    for k, ev in events.items():
        # The Vanguard's death: at this mark (0, 12) the effects (96) that are still open begin once more. Seen on the PC build (2026-12-19): the flash of
        # 15024 comes at 3.8 s and again at 6.6 s, when the body goes; 15026, over by then, does not
        for at in [x[1] for x in ev if x[0] == 0 and x[3][0] == 12]:
            events[k] = sorted(ev + [(96, at, e, w) for kind, b, e, w in ev if kind == 96 and b < at < e], key=lambda x: x[1])
    if group:                                                # its own version of some of the animations
        anims.update({int(n[4:-4]): d for n, d in ani.items() if re.match(r'a%02d_\d+\.hkx$' % (group // 10000), n) and len(d) > 64})
        events.update({k - group: e for k, e in events.items() if group <= k < group + 10000})
    muzzle = {w[2]: w[1] for ev in events.values() for kind_, _, _, w in ev if kind_ == 2}
    S = P['SpEffectParam'][1]                             # effects it always has; bosses carry a "level" that raises everything

    def rate(k):
        return float(np.prod([S[who['spEffectID%d' % i]][k] for i in range(5) if who['spEffectID%d' % i] > 0]))
    o.dummy[220] = (o.dummy[220][0], *o.dummy[220][1]) if len(o.dummy[220]) == 2 else o.dummy[220]     # the point to lock on to
    o.attacks = attacks(o, P, 'Npc', who['behaviorVariationId'], muzzle=muzzle, rate=rate) if len(anims) > 1 else []
    o.stats = (who['hp'] * rate('maxHpRate'), who['stamina'] * rate('maxStaminaRate'), *(who['def_phys'] * rate('physicsDiffenceRate') * (1 + who[way] / 100) for way in ('def_slash', 'def_blow', 'def_thrust')), who['physGuardCutRate'] / 100, who.get('staminaGuardDef', 0) / 100, who['hitRadius'], who['hitHeight'], who['turnVellocity'],
               who['superArmorLimitDamage'], who['knockbackRate'] / 100, who['guardKnockbackCutRate'] / 100, *o.dummy[220],
               int(any(t['DefChrId'] == int(name[1:]) for t in P['ThrowParam'][1].values())), who['materialSfx'])
    o.mana = 0, 0, 0, 0, who['def_mag'] * rate('magicDiffenceRate'), who['def_fire'] * rate('fireDiffenceRate'), who['magGuardCutRate'] / 100, who['fireGuardCutRate'] / 100
    o.points = named_points(o, events, sf.Flver0(es[name + '.flver']))
    lamps(o, events)
    return kind, o, anims, events


def debris(name):
    """Every piece hangs on one bone, and its vertices are given from there. Here the bones are moved to the middle of the pieces,
    so that they can turn about it"""
    ob = objects.Object(name.split('_')[0])
    fl = sf.Flver0(ob.files[name + '.flver'])
    bind = bone_world(fl)
    sk = type('Pieces', (), {'names': [b['name'] for b in fl.bones], 'parent': [-1] * len(fl.bones), 'rest': np.tile([0, 0, 0, 0, 0, 0, 1.0], (len(fl.bones), 1))})
    o = Out(sk)
    add_model(o, fl, ob.textures, bumps=False)
    at = [[] for _ in fl.bones]
    for v, first in zip(o.verts, [m[4] for m in o.mesh]):
        for k in np.unique(v['bone'][:, 0]):
            b, mine = o.pal[first + k][0], v['bone'][:, 0] == k
            v['pos'][mine] = v['pos'][mine] @ bind[b][:3, :3].T + bind[b][:3, 3]
            v['normal'][mine, :3] = np.round(v['normal'][mine, :3] @ bind[b][:3, :3].T)
            at[b].append(v['pos'][mine])
    used = [b for b in range(len(at)) if at[b]]          # only bones that carry a piece
    for b in used:
        p = np.concatenate(at[b])
        sk.rest[b, :3] = (p.min(0) + p.max(0)) / 2
    for i, (b, _) in enumerate(o.pal):
        m = np.eye(4)
        m[:3, 3] = -sk.rest[b, :3]
        o.pal[i] = (used.index(b), m)
    sk.names, sk.parent, sk.rest = [sk.names[b] for b in used], [-1] * len(used), sk.rest[used]
    o.attacks, o.stats, o.points = [], (0,) * 19, []
    return name, o, {}, {}


def shiny(name):
    """A thing of the map that does not move, with bump and shine maps. Its first bone is its place, two more are corners of the box around it"""
    ob = objects.Object(name)
    o = Out(type('Thing', (), {'names': [b['name'] for b in ob.flver.bones]}))
    add_model(o, ob.flver, ob.textures)
    for v, m in zip(o.verts, o.mesh):
        v['bone'], v['weight'] = 0, (255, 0, 0, 0)
    o.mesh = [(*m[:4], 0, 1, *m[6:]) for m in o.mesh]
    o.pal = [(0, np.eye(4))]
    mtd = o.mtds[ob.flver.materials[0]['mtd'].split('\\')[-1].lower()]
    if mtd_int(mtd, 'g_LightingType') == 3:                  # it mirrors its surroundings. They are those of its place: row 0 of the light for all of them
        r = load_bnd('DRAWPARAM/a08_drawparam.parambnd')['m08_LightBank'][1][0]
        env = 'envspc_m08_%03d' % r['envSpc_%d' % mtd_int(mtd, 'g_EnvSpcSlotNo')]
        o.tex.append(all_round({t['name'].lower(): t for t in sf.Tpf(read(os.path.join(GAME, 'MAP', 'M08', 'm08_9999.tpf'))).textures}[env]))
        if len({r['envSpc_col' + c] for c in 'RGB'}) > 1:
            raise ValueError('coloured surroundings')
        o.mesh = [(*m[:3], m[3] | MIRROR | round(r['envSpc_colR'] / 255 * r['envSpc_colA'] / 100 * 64) << 16, *m[4:]) for m in o.mesh]
        print('mirrors', env)
    lo, hi = objects.bounds(ob.flver)
    o.sk.names, o.sk.parent, o.sk.rest = ['place', 'low', 'high'], [-1] * 3, np.array([[*p, 0, 0, 0, 1.0] for p in ((0, 0, 0), lo, hi)])
    o.attacks, o.stats, o.points = [], (0,) * 19, []
    print('size', lo, hi)
    return name, o, {}, {}


def bows():
    """The bows, with a bone for the string and the movements of it that go with the body's, and the arrow: its tip at 0, pointing along +z"""
    from ffx import load_bank
    P, moves = load_bnd('GAMEPARAM/gameparamna.parambnd'), {}
    for k, c in enumerate(CLASSES):
        for w in weapons(P, k)[0]:
            if w['weaponCategory'] != BOW:
                continue
            n = 'wp_a_%04d' % w['equipModelId']
            models, tex = part(n)
            es = sf.Bnd3(read(os.path.join(GAME, 'PARTS', n + '.partsbnd'))).entries
            ani = {e['name'].split('\\')[-1].lower(): e['data'] for e in sf.Bnd3(next(e['data'] for e in es if e['name'].lower().endswith('.anibnd'))).entries}
            o = Out(Skeleton(ani['skelton.hkx']))
            add_model(o, models[n], tex)
            for e, d in ani.items():
                m = re.match(r'a(\d+)_(\d+)\.hkx$', e)
                if m:
                    moves[int(m[1]) * 10000 + int(m[2])] = d
            o.attacks, o.points, o.stats = [], [], (0,) * 19
            write('bow%d' % k, o, moves, {})
    bank = load_bank('m08', 'commoneffects', 'commonresources')
    fl = sf.Flver0(bank['s1600.flver'])
    o = Out(type('Arrow', (), {'names': [b['name'] for b in fl.bones], 'parent': [-1] * len(fl.bones), 'rest': np.tile([0, 0, 0, 0, 0, 0, 1.0], (len(fl.bones), 1))}))
    add_model(o, fl, {t['name'].lower(): t for t in sf.Tpf(bank['s1600.tpf']).textures}, bumps=False)
    o.pal = [(0, m) for _, m in o.pal]
    o.sk.names, o.sk.parent, o.sk.rest = o.sk.names[:1], [-1], o.sk.rest[:1]
    o.attacks, o.points, o.stats = [], [], (0,) * 19
    print('size', o.verts[0]['pos'].min(0), o.verts[0]['pos'].max(0), [m for _, m in o.pal])
    write('arrow', o, {}, {})


STONE = (0.424, 0.384, 0.345)                            # its colour in the effects of the Vanguard's blows


def stones(name):
    """One stone many times over, so that a cloud of them is drawn at once (engine/sfx.c places the bones)"""
    from ffx import load_bank
    bank = load_bank('m08', 'commoneffects', 'commonresources')
    fl = sf.Flver0(bank[name + '.flver'])
    o = Out(type('Stones', (), {'names': [b['name'] for b in fl.bones]}))
    add_model(o, fl, {t['name'].lower(): t for t in sf.Tpf(bank[name + '.tpf']).textures}, bumps=False)
    if len(o.mesh) != 1 or len(o.pal) != 1:
        raise ValueError('not one simple piece')
    v, idx = o.verts[0], o.idx[0]
    v['pos'] = v['pos'] @ o.pal[0][1][:3, :3].T + o.pal[0][1][:3, 3]
    v['color'][:, :3] = np.round(v['color'][:, :3] * STONE)
    v['weight'] = (255, 0, 0, 0)
    copies = []
    for i in range(PALETTE):
        copies.append(v.copy())
        copies[-1]['bone'] = i
    o.verts, o.idx = copies, [idx + np.uint16(len(v) * i) for i in range(PALETTE)]
    first = o.mesh[0]
    o.mesh = [(0, len(idx) * PALETTE, *first[2:4], 0, PALETTE, *first[6:])]
    o.pal = [(i, np.eye(4)) for i in range(PALETTE)]
    o.nv, o.ni = len(v) * PALETTE, len(idx) * PALETTE
    o.sk.names, o.sk.parent, o.sk.rest = ['stone%d' % i for i in range(PALETTE)], [-1] * PALETTE, np.tile([0, 0, 0, 0, 0, 0, 1.0], (PALETTE, 1))
    o.attacks, o.stats, o.points = [], (0,) * 19, []
    print('size', v['pos'].min(0), v['pos'].max(0))
    return name, o, {}, {}


def packed(anims, events, sk, reach=8):
    """-> heads, events, data, how many of the first two"""
    heads, evs, blob, done = bytearray(), bytearray(), bytearray(), {}
    rest = sk.rest
    ne = na = 0
    for aid in sorted(anims):
        if anims[aid] not in done:
            try:
                a = Anim(anims[aid])
            except KeyError as e:
                print('left out', aid, e)
                continue
            if abs(a.poses[..., 7:] - 1).max() > .01:
                bad = [n for n in (sk.names[b] for b in np.unique(np.argwhere(abs(a.poses[..., 7:] - 1) > .01)[:, 1])) if not n.endswith('Nub')]
                if bad:
                    print('scaled bones ignored in', aid, bad[:4])
            d, stride = pack_anim(a, rest, reach)
            done[anims[aid]] = len(a.poses), a.duration, len(blob), stride
            blob += d
        poses, duration, at, stride = done[anims[aid]]
        e = events.get(aid, [])
        heads += struct.pack('<I2Hf3I', aid, poses, len(e), duration, ne, at, stride)
        for kind, s, t, w in e:
            evs += struct.pack('<I2f8i', kind, s, t, *w)
        ne += len(e)
        na += 1
    return heads, evs, blob, na, ne


def main(what):
    if what == 'players':
        return players()
    if what in ('moves', 'faces') or what[0] == 'p':
        return players(what)
    if what == 'bows':
        return bows()
    write(*(ghost(what) if what in GHOSTS else shiny(what) if what in objects.SHINY else debris(what) if what[0] == 'o' else stones(what) if what[0] == 's' else enemy(what)))


def tight(t):
    """A picture's bytes with every level as wide as it is. On the disc the smaller ones of a picture whose width is no power of two keep the first one's rows"""
    w, h, size, rows, out, at = t['w'], t['h'], {1: 8}.get(sf.TPF_BC.get(t['format'], 0), 16), (t['w'] + 3) // 4, b'', 0
    if not w & (w - 1) or t['format'] not in sf.TPF_BC:
        return t['data']
    while at < len(t['data']):
        for y in range((h + 3) // 4):
            out += t['data'][at:at + (w + 3) // 4 * size]
            at += rows * size
        if w == h == 1:
            break
        w, h = max(w // 2, 1), max(h // 2, 1)
    return out


def write(name, o, anims, events):
    rest = o.sk.rest
    heads, evs, blob, na, ne = packed(anims, events, o.sk, o.reach or 8)
    tex_head, tex_blob = bytearray(), bytearray()
    for t in [dict(t, data=tight(t)) for t in o.tex]:
        tex_head += struct.pack('<2H3Bx2I', t['w'], t['h'], sf.TPF_BC.get(t['format'], 0), t['mips'] or 16, t['name'].lower() in SKIN, len(tex_blob), len(t['data']))
        tex_blob += t['data'] + b'\0' * (-len(t['data']) % 16)
    ib = np.concatenate(o.idx).tobytes()
    ib += b'\0' * (-len(ib) % 4)
    out = os.path.join(REPO, 'port', 'demake', 'data', name + '.dchr')
    with open(out, 'wb') as f:
        f.write(MAGIC + struct.pack('<13I52f', VERSION, len(o.sk.names), len(o.tex), len(o.mesh), len(o.pal), o.nv, o.ni, na, ne, len(blob), len(tex_blob), len(o.attacks), len(o.points), *o.stats, o.reach, *(0,) * 5, o.arrows, *o.mana, *(sum(o.spells, ()) + (0,) * 18)[:18]))
        upper = []                                       # the bones a shield arm's pose can take over while the legs walk
        for i, (p, r) in enumerate(zip(o.sk.parent, rest)):
            upper.append(o.sk.names[i] == 'Upper_Root' or p >= 0 and upper[p])
            f.write(struct.pack('<hH7f', p, int(upper[i]), *r[:7]))
        f.write(tex_head)
        o.shown += [0] * (len(o.mesh) - len(o.shown))
        f.write(b''.join(struct.pack('<6I2i2fI', *m, k) for m, k in zip(o.mesh, o.shown)))
        f.write(b''.join(struct.pack('<I12f', b, *m[:3].reshape(-1)) for b, m in o.pal))
        for judge, phys, level, cost, stam, v, t, dec, hits, shot, more, magic_ in o.attacks:
            f.write(struct.pack('<if3i3f9fiifif4f3ii', judge, phys, level, cost, round(stam), v, t, dec, *shot, *more, *magic_, len(hits)))
            for b1, p1, b2, p2, r in hits + [(0, (0, 0, 0), 0, (0, 0, 0), 0)] * (4 - len(hits)):
                f.write(struct.pack('<2h7f', b1, b2, *p1, *p2, r))
        for n, b, m in o.points:
            f.write(struct.pack('<2i12f', n, b, *np.asarray(m).reshape(-1)))
        f.write(np.concatenate(o.verts).tobytes() + ib + heads + evs + blob + tex_blob + struct.pack('<96f', *sum(o.gear, ()), *sum(o.hands, ())))
    print('points', [(n, o.sk.names[b]) for n, b, _ in o.points])
    print('attacks', [(a[0], round(a[1]), len(a[8])) for a in o.attacks], 'hp, stamina, defence (slash, blow, thrust), guard, guard stamina, radius, height, turn, armour, push cut, push cut on guard', [round(float(x), 2) for x in o.stats])
    print('%s: %d vertices, %d triangles in %d meshes, %d textures (%.1f MB), %d animations (%.1f MB), %d events' %
          (out, o.nv, o.ni // 3, len(o.mesh), len(o.tex), len(tex_blob) / 1048576, na, len(blob) / 1048576, ne))


if __name__ == '__main__':
    main(sys.argv[1])
