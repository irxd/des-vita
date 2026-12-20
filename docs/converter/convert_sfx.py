"""Flames, sparks, glow, smoke and mist of a map section: the particle emitters of the game's effects and where the MSB puts them
  port/venv/Scripts/python tools/demake/convert_sfx.py m08_00_00_00
Writes port/demake/data/<name>.sfx (engine/sfx.c; git-ignored: it holds the user's game data, never share it).

An effect is a tree of actions. Read here: 2023 a particle emitter with 71 (look), 28 / 30 / 31 / 32 (where and how fast they start), 55 / 84 (pull)
and 35 (offset); 2117 picks a version by distance. The meaning of the numbers is read off the files, see docs/NOTES.md.

Besides those at their places: effects that something in the game sets off (`bursts`): blows (numbered like their sounds, see convert_snd.py),
what the animations name, and the souls of the dead.
"""
import os, struct, sys
import numpy as np
from ffx import Effect, load_bank
from mapstats import GAME, REPO, read, sf
from msb import Msb
from convert_event import glints
from convert_hit import PART
from convert_chr import Out, add_model
from convert_map import mtd_int, rotation

STEPS = 16
DROPPED, SACK, PULSE = 990000, 99044, 10 / 3                      # it shines up and down in so many seconds
# one way for all: [first of the size, how many, spread angle, speed, its variance, first of the four scale numbers]
SHAPES = {28: (None, 0, 1, 3, 4, 5), 30: (1, 1, 2, 4, 5, 6), 31: (1, 1, 2, 4, 5, 6), 32: (1, 3, 4, 6, 7, 8)}


def curve(keys, life):
    if not isinstance(keys, list):
        keys = [(0, keys)]
    t, v = np.array([k for k, _ in keys], float), np.array([x for _, x in keys], float)
    at = np.linspace(0, life, STEPS)
    return np.interp(at, t, v) if v.ndim == 1 else np.stack([np.interp(at, t, v[:, c]) for c in range(v.shape[1])], 1)


def at0(v):
    return float(v[0][1]) if isinstance(v, list) else float(v)


def emitters(params, near=0.0, far=80.0, off=(0, 0, 0)):
    """-> [{...}] of all emitters below these parameters that go on for ever. off: how far those above them have moved them"""
    out = []
    for t, v in params:
        if t not in (31, 32) or not v[0]:
            continue
        kind, p = v
        if kind == 2117:                                 # one version for each range of distances
            ends = [x for q, x in p if q not in (31, 32)]
            ends = ends[0] if ends and isinstance(ends[0], list) else ends
            a = 0.0
            for child, b in zip([x for x in p if x[0] in (31, 32)], ends):
                out += emitters([child], a, min(float(b), far), off)
                a = float(b)
            continue
        sub = {x[1][0]: [y for _, y in x[1][1]] for x in p if x[0] == 32 and x[1][0]}
        at = [a + float(b) for a, b in zip(off, sub.get(35, [0, 0, 0]))]
        if kind != 2023:
            out += emitters(p, near, far, at)
            continue
        look, shape = sub.get(71), next((k for k in SHAPES if k in sub), None)
        rest = [y for q, y in p if q not in (31, 32)]    # -1, start, interval, how many at once, duration, 1, 0, most alive, ...
        interval, count, most = float(rest[2]), int(at0(rest[3])), int(rest[7])
        if look is None or shape is None or interval > 60 or most <= 0 or rest[0] > 0 or float(rest[4]) >= 0:      # the last two: it ends (once)
            continue
        s, f = sub[shape], SHAPES[shape]
        size = [at0(s[f[0] + i]) for i in range(f[1])] if f[0] else []
        pull = sub.get(84) or sub.get(55) or [0]
        life = float(look[3])
        if isinstance(look[12], list) and look[12][-1][1][3] == 0 and look[12][-1][0] > 0:      # faded out before its time: then it makes room for the next
            life = min(life, float(look[12][-1][0]))
        col = curve(look[12], life)
        out.append(dict(near=near, far=far, tex=look[1], blend=look[5], cols=max(look[6], 1), frames=max(look[7], 1), life=life, w=curve(look[10], life), h=curve(look[11], life),
                        col=col, frame=curve(look[9], life), turn=(look[13], look[14], at0(look[15])), box=(size * 3)[:3] if len(size) == 1 else size or [0, 0, 0],
                        ball=len(size) == 1, lit=float(look[25]), spread=at0(s[f[2]]), speed=at0(s[f[3]]), vary=at0(s[f[4]]), scale=[at0(x) for x in s[f[5]:f[5] + 4]], pull=at0(pull[0]),
                        wander=at0(pull[3]) if 84 in sub else 0.0, offset=at, interval=interval, count=max(count, 1), most=most))
    return out


SIGN = 115                                               # a letter of a message on the ground: one of 25 by chance; engine/event.c writes five of them in a row
SOULS = 189                                              # a dead enemy's, flies to the player; which one it is was seen on the PC build
NONE = dict(shape=0, along=0, start=0.0, emit=0.0, lit=-1.0, drag=0.0, turned=np.eye(3), birth=np.zeros((STEPS, 8)), near=0.0, far=40.0, cols=1, frames=1, frame=np.zeros(STEPS), turn=(0, 0, 0), box=(0, 0, 0),
            ball=False, wander=0.0, interval=0.0, camera=False, spread=0.0, speed=0.0, vary=0.0, scale=(1, 0, 1, 0), pull=0.0, sink=0.0, each=0.0, until=0.0, orbit=np.zeros((STEPS, 3)))
RING = 19
STREAK = 34                                              # a band, bright in the middle


def turn(deg):
    """An effect's own rotation. Here what comes out goes along z and 90 degrees about x turn it up (smoke), so x and y count the other way than in maps"""
    return rotation((-deg[0], -deg[1], deg[2]))


def mean(v, most=1e9):
    """a curve's mean up to that time"""
    if not isinstance(v, list):
        return float(v)
    t = np.linspace(0, min(v[-1][0], most), 32)
    return float(np.interp(t, [a for a, _ in v], [b for _, b in v]).mean())


def fallen(v, life):
    """how far down a pull that changes has moved something, at each of the STEPS"""
    t = np.linspace(0, life, 301)
    a = np.interp(t, [a for a, _ in v], [b for _, b in v]) if isinstance(v, list) else np.full(301, float(v))
    for _ in range(2):
        a = np.concatenate([[0], np.cumsum((a[1:] + a[:-1]) / 2 * (t[1] - t[0]))])
    return np.interp(np.linspace(0, life, STEPS), t, a)


def sack(bank):
    """What the player drops: effect 99044. Nothing lights its model (S[NL].mtd): its picture times the colour is added, as with the puffs.
    -> (an emitter that stands for it, its triangles with the corners in the order that faces out: place, where in the picture)"""
    def looks(params):
        for t, v in params:
            if t in (31, 32) and v[0]:
                yield from [[y for _, y in v[1]]] if v[0] == 61 else looks(v[1])
    look = next(looks(Effect(bank['f%07d.ffx' % SACK]).params))
    fl = sf.Flver0(bank['s%04d.flver' % look[0]])
    o = Out(type('Sack', (), {'names': [b['name'] for b in fl.bones]}))
    add_model(o, fl, {t['name'].lower(): t for t in sf.Tpf(bank['s%04d.tpf' % look[0]]).textures}, bumps=False)
    v, tri = o.verts[0], np.asarray(o.idx[0]).reshape(-1, 3).copy()
    p, n = v['pos'].astype(float), v['normal'][:, :3].astype(float)
    wrong = (np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]]) * n[tri].sum(1)).sum(1) < 0
    tri[wrong] = tri[wrong][:, ::-1]
    pulse = [k for k in look[9] if PULSE / 2 - .01 < k[0] < PULSE * 1.5 + .01]           # from one brightest moment to the next: the file says ten of them
    return dict(far=80.0, tex=look[0], blend=look[8], life=PULSE, interval=0.0, count=1, most=1, shape=5, w=np.ones(STEPS), h=np.ones(STEPS), offset=(0, 0, 0), col=curve([(k - PULSE / 2, c) for k, c in pulse], PULSE)), np.concatenate([p, v['uv'] / 1024.0], 1)[tri.reshape(-1)].astype('<f4')


def stone(look, go, start, life, count, base):
    """stones that fly up: model 9010. Seen on the PC build, following single ones over 7 frames (2026-12-17): the first curve slows them down along their
    way, the second pulls them down, both go on with their last value; sizes are the base times 1 to the given number, for each side; 1.5 come out in 1/15 s"""
    t = np.linspace(0, life, 301)
    sums = lambda v: np.concatenate([[0], np.cumsum((v[1:] + v[:-1]) / 2 * (t[1] - t[0]))])
    along, down = (np.interp(t, [a for a, _ in go[k]], [b for _, b in go[k]]) for k in (2, 3))
    table = np.stack([np.interp(np.linspace(0, life, STEPS), t, v) for v in (sums(sums(-along)), sums(-along), sums(sums(down)), 0 * t)], 1)
    rate = [at0(x) for x in look.get(34, [0, 0, 0])] + [0] * (STEPS - 3)
    size = look[61]
    return {**base, 'shape': 3, 'tex': STREAK, 'blend': 0, 'life': life, 'count': count, 'most': count, 'emit': count / 22.5, 'box': [at0(x) for x in size[1:4]], 'ball': True,
            'scale': (*map(float, size[4:7]), 0), 'w': np.array(rate), 'h': np.zeros(STEPS), 'col': table,
            'birth': np.tile([at0(start[2]), float(go[0]), float(go[1]), at0(start[1]), 1, 0, 1, 0], (STEPS, 1))}


# what a scene shows (convert_scene.py), and for how many seconds: the walk in the fog before the tutorial. The fog goes on until the scene is over
FOG = 0.4                                                # of the fog's puffs: all of them hide each other, and every one costs the Vita time
# what the spells of a new game show, and for how long at most: in the hands (200, 230 or 231 of the animation's event 114, then two digits of the spell's
# sfxVariationId), flying and hitting (Bullet), and Water Veil's while it is on
SPELLS = {20005: 1, 20013: 1, 20011: 1.4, 23001: 1.4, 23012: 1.4, 23101: 3.4, 23112: 3.4, 20505: 1.0, 20506: 1.5, 21313: 1.3, 21314: 1.5, 21112: 60}
VEIL = (0.70, 0.64, 0.53, 1.3)
spell = False                                            # converting one of them now
once = False                                             # or what an effect that stands at a place shows but once, when a script turns it on
ORBIT = 4
SCENE = {'m08_00_00_00': {38000: 0, 38001: 39, 38002: 4, 38003: 17},
         'm08_02_00_00': {38301: 3, 38302: 3}}                # the Dragon God strikes the player: scene 80200
CONE = (None, 0, 2, 4, 5, 6)                              # shape 29, met only there; its first number (13) is not understood and left out


def bursts(params, bank, turned=np.eye(3), off=np.zeros(3), seen=(), lasts=0):
    """-> the emitters of an effect that begins now and ends: puffs (2023), streaks (2022), one picture (2101 with 20), drops (2020 with a model, drawn as
    streaks) and what a blade leaves behind it (2104). lasts: seconds, for those that would go on until stopped. turned, off: where the parts above it in the tree have put it"""
    out = []
    for t, v in params:
        if t not in (31, 32) or not v[0]:
            continue
        kind, p = v
        f = 'f%07d.ffx' % kind
        if t == 31 and not p and f in bank and kind not in seen:
            fx = Effect(bank[f])
            for part in (fx.params, fx.params2, *(a for s in fx.states for _, a in s)):
                out += bursts(part, bank, turned, off, (*seen, kind), lasts)
            continue
        if kind == 2123 and not (spell or once):                       # rings on water, one after the other: model 19, a flat piece of 1.8 m with its picture. Drawn as a
            for _, (_, q) in (x for x in (p[0][1][1] if p and p[0][0] == 32 and p[0][1][0] == 87 else p) if x[0] in (31, 32) and x[1][0] == 2020):      # puff that lies on the ground
                m = next((x[1][1] for x in q if x[0] == 31 and x[1][0] == 2101), [])
                look = next(([y for _, y in x[1][1]] for x in m if x[0] == 32 and x[1][0] == 61), [0])
                when, life = [y for a, y in q if a not in (31, 32)], float(([y for a, y in m if a not in (31, 32)] or [0])[0])
                if look[0] != RING or not 0 < life < 10:
                    continue
                times, start, gap = int(when[0]), float(when[1]), float(when[2])
                if times < 0:                                # until it is stopped
                    times = int(lasts / gap) if gap > 0 else 0
                if not times:
                    continue
                col = curve(look[9], life) * (2, 2, 2, 1)
                if gap <= 0:                                 # all at once: one, as strong as all
                    col[:, 3], times = 1 - (1 - col[:, 3]) ** times, 1
                out.append({**NONE, 'turned': turned, 'offset': off, 'tex': RING, 'blend': look[8], 'along': 3, 'lit': float(look[14]), 'life': life, 'start': start, 'emit': (times - 1) * gap, 'count': times, 'most': times,
                            'w': curve(look[1], life) * 1.8, 'h': curve(look[2], life) * 1.8, 'col': col, 'turn': (0, 360, 0), 'birth': np.tile([0, 0, 0, 0, 1, 0, 1, 0.0], (STEPS, 1))})
            continue
        if kind == 2117 or kind == 87 and not (spell or once):                         # versions: the first will do
            out += bursts([x for x in p if x[1] and x[0] in (31, 32) and x[1][0]][:1], bank, turned, off, seen, lasts)
            continue
        sub = {x[1][0]: [y for _, y in x[1][1]] for x in p if x[0] == 32 and x[1][0]}
        rest = [y for q, y in p if q not in (31, 32)]
        to, at = turned, off
        if 35 in sub:
            at = off + turned @ np.array(sub[35][:3], float)
            to = turned @ turn(sub[35][3:6])
        if 36 in sub:                                    # after it: how far off it may be by chance, not used
            at = at + to @ np.array(sub[36][:3], float)
        base = {**NONE, 'turned': to, 'offset': at}
        if once and kind == 2020 and 10 in sub and 34 in sub:
            # Emitters that circle. Read from the finished vertices in the PC build's memory (2026-12-19): the 2023 below says when they are let out, one a
            # step, this one how often each lets out a puff, and until when. 10: how far from the middle they begin, by when; they stay that far off.
            # 34: degrees a second about y, x and z, the same for all. Their puffs fly straight away from the middle
            for k in bursts([x for x in p if x[0] == 31], bank, to, at, seen, lasts):
                until = float(rest[1]) + float(rest[3])
                k['birth'][:, 3] = curve(sub[10][1], k['emit'])
                y, x, z = (curve(v, until) for v in sub[34][:3])
                out.append({**k, 'shape': ORBIT, 'each': float(rest[2]), 'until': until, 'orbit': np.stack([x, y, z], 1)})
            continue
        if once and kind == 2101 and 14 in sub:              # parts that begin later, and fall
            for k in bursts(p, bank, to, at, seen, lasts):
                out.append({**k, 'start': k['start'] + float(rest[3]), 'sink': at0(sub[1][3]) if 1 in sub else 0.0})
            continue
        if spell and kind in (2020, 2024) and any(a == 31 and x[0] == 2023 for a, x in p):      # emitters that are let out: taken as standing still
            out += bursts(p, bank, to, at, seen, lasts)
            continue
        pull = sub.get(84) or sub.get(55) or [0, 0]
        if kind == 2104:
            out.append({**base, 'shape': 2, 'box': [at0(p[5][1])] * 3 if spell else base['box'], 'tex': p[0][1], 'blend': p[1][1], 'life': float(p[7][1]), 'count': 1, 'most': 1, 'w': np.ones(STEPS), 'h': np.ones(STEPS), 'col': curve(next(y for q, y in p if q == 17), 1)})
        elif kind in (2022, 2023) and (66 in sub or 71 in sub):
            look, shape = sub.get(66) or sub.get(71), next((k for k in (*SHAPES, 68, *([74] if spell else [29] if lasts else [])) if k in sub), None)
            if shape is None:
                continue
            f, s = CONE if shape == 29 else SHAPES.get(31 if shape == 74 else shape, SHAPES[28]), sub[shape]
            life, times, start, interval, most = float(look[1 if 66 in sub else 3]), rest[0], float(rest[1]), float(rest[2]), int(rest[7] if kind == 2023 else rest[8])
            interval = max(interval, 1 / 30)             # no time between: every picture, 30 a second
            emit = float(rest[4])
            if times > 0:
                emit = min(emit, (times - 1) * interval) if emit > 0 else (times - 1) * interval
            if emit < 0:                                 # goes on until it is stopped
                if not lasts:
                    continue
                emit = lasts
            if interval > 60:                            # only once
                times, emit = 1, 0.0
            n = max(1, min(round((emit / interval + (1 if times > 0 else 0)) * mean(rest[3], max(emit, 1e-3))), 4000 if lasts or once else max(most, 1) * 2))
            birth = np.zeros((STEPS, 8))                 # over the time in which they come out: spread, speed, its variance, size of the ball, scales
            for c, i in ((0, f[2]), (1, f[3]), (2, f[4]), (4, f[5]), (5, f[5] + 1), (6, f[5] + 2), (7, f[5] + 3)):
                birth[:, c] = curve(s[i], max(emit, 1e-3))
            if f[0] and f[1] == 1:
                birth[:, 3] = curve(s[f[0]], max(emit, 1e-3))
            size = [at0(s[f[0] + i]) for i in range(3)] if f[0] and f[1] == 3 else [0, 0, 0]
            own = dict(shape=1, tex=STREAK, blend=look[2], w=curve(look[3], life), h=curve(look[4], life), col=curve(look[5], life)) if 66 in sub else \
                dict(tex=look[1], blend=look[5], cols=max(look[6], 1), frames=max(look[7], 1), w=curve(look[10], life), h=curve(look[11], life), col=curve(look[12], life),
                     frame=curve(look[9], life), turn=(look[13], look[14], at0(look[15])), lit=float(look[25]), along=int(look[18] == 0 and look[5] != 4 and shape == 28))      # seen on the PC build for blood; that this number says it is a guess
            scene = lasts and not spell
            if scene and kind == 2023 and float(look[25]) >= 0:
                n = round(n * FOG)
            if scene and kind == 2023 and look[5] == 4:  # the scene's light: its picture turns inside its tall outline; some lie on the ground
                own['along'] = 2 if look[22] else 3
            out.append({**base, **own, 'far': 200.0 if scene else NONE['far'], 'life': life, 'start': start, 'emit': emit, 'count': n, 'most': n, 'birth': birth, 'box': size, 'ball': 2 if shape == 30 else 3 if shape == 31 and max(v for _, v in s[1]) > 0.02 else f[1] == 1, 'pull': mean(pull[0], life), 'fall': fallen(pull[0], life), 'drag': mean(pull[1])})
        elif kind == 2101 and 20 in sub:                 # one picture, its frames in turn
            s, life = sub[20], float(rest[0])
            if 0 < life < 10:
                out.append({**base, 'tex': s[0], 'blend': s[4], 'cols': max(s[6], 1), 'frames': max(s[6], 1), 'life': life, 'w': curve(s[1], life), 'h': curve(s[2], life), 'col': curve(s[5], life),
                            'frame': np.minimum(curve(s[8], life), max(s[6], 1) - 1), 'count': 1, 'most': 1, 'birth': np.tile([0, 0, 0, 0, 1, 0, 1, 0.0], (STEPS, 1))})
        elif kind == 2020:
            m = next((x[1][1] for x in p if x[0] == 31 and x[1][0] == 2101), None)
            s = {x[1][0]: [y for _, y in x[1][1]] for x in m or [] if x[0] == 32 and x[1][0]}
            if 79 in s and 1 in s and 8 in sub:              # what it looks like stands one level further down
                m = next((x[1][1] for x in next(x[1][1] for x in m if x[0] == 32 and x[1][0] == 79) if x[0] == 31 and x[1][0] == 2101), [])
                look = {x[1][0]: [y for _, y in x[1][1]] for x in m if x[0] == 32 and x[1][0]}
                life = float(([y for q, y in m if q not in (31, 32)] or [0])[0])
                if look.get(61, [0])[0] == 9010 and 0 < life < 10 and rest[0] > 0:
                    out.append(stone(look, s[1], sub[8], life, int(rest[0]) * int(at0(sub[8][5])), base))
                continue
            if lasts and not spell and s.get(61, [0])[0] == 9010 and 1 in s and 8 in sub:
                out.append(stone(s, s[1], sub[8], float([y for q, y in m if q not in (31, 32)][0]), int(at0(sub[8][5])), base))
                continue
            how = next((k for k in (10, 4) if k in sub), None)
            if 61 in s and 1 in s and how and s[61][0] != 19:
                body, go, life = s[61], s[1], float([y for q, y in m if q not in (31, 32)][0])
                wide = max(at0(body[1]), at0(body[3]))
                if wide > 0.2:                           # no drop: a shard with a shape of its own
                    continue
                out.append({**base, 'shape': 1, 'tex': STREAK, 'blend': 2, 'w': np.full(STEPS, wide * 0.6), 'h': np.full(STEPS, wide), 'col': curve(body[9], life), 'life': life,
                            'count': int(at0(sub[how][4 if how == 10 else 3])), 'most': 1, 'pull': mean(go[3]), 'drag': max(0.0, -mean(go[2]) / max(float(go[0]), 0.1)),
                            'birth': np.tile([max(at0(sub[how][1]), at0(sub[how][2])), float(go[0]), float(go[1]), 0, 1, 0, 1, 0], (STEPS, 1))})
        else:
            out += bursts(p, bank, to, at, seen, lasts)
    return out


def spell_sounds(effect):
    """the sounds an effect's file names (75)"""
    def look(params):
        for t, v in params:
            if t in (31, 32):
                if v[0] == 75:
                    yield v[1][0][1]
                yield from look(v[1])
    fx = Effect(load_bank('m08', 'commoneffects', 'commonresources')['f%07d.ffx' % effect])
    return {*look(fx.params), *look(fx.params2)}


LASTING = {210}                                          # the lamp at the player's belt: the program itself puts it there
LONG = 4.0                                               # seconds of it; engine/game.c begins the next one then (AURA)


def wanted(name):
    """the numbers of the effects that something can set off in this section"""
    from convert_chr import entries, tae, weapon_groups
    out, grounds = {SOULS, 210}, set()
    with open(os.path.join(REPO, 'port', 'demake', 'data', name + '.dhit'), 'rb') as f:
        head = struct.unpack('<4s6I3f', f.read(40))
        f.seek(40 + head[2] * PART.size)
        tri = np.frombuffer(f.read(head[3] * 52), np.dtype([('v', '<f4', 12), ('part', '<u2'), ('surface', '<u2')]))
        grounds = {int(x) % 100 for x in np.unique(tri['surface'] & 255)}
    solid = {50, 56, 59} | grounds
    for m in solid:
        out |= {100000000 + way * 10000 + strong * 1000 + m for way in range(3) for strong in range(2)} | {105000000 + m}
    for who in ('c2020', 'c1030'):                           # what always shines on them: event 100 of how they stand
        LASTING.update(w[0] for n, d in entries(who, who + '.anibnd').items() if n.endswith('.tae') for kind, _, _, w in tae(d).get(0, []) if kind == 100)
    files = [('c0000', ('a00', 'a48', *('a%02d' % g for g in weapon_groups())))] + [(c, None) for c in ('c2000', 'c2010', 'c2020', 'c1030')]
    for who, banks in files:
        for n, d in entries(who, who + '.anibnd').items():
            if n.endswith('.tae') and (banks is None or n[:3] in banks):
                for ev in tae(d).values():
                    for kind, _, _, w in ev:
                        if kind in (96, 100, 118, 120):       # 120: of the player's death, one number for each kind of player; the living first
                            out.add(w[0])
                        elif kind == 112:
                            out |= {w[0] + g for g in grounds}
                        elif kind == 116:
                            out |= {w[0] + m - 50 for m in (56, 59)}
    return sorted(int(x) for x in out)


def main(name):
    msb = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', name + '.msb')))
    bank = load_bank('m08', 'commoneffects', 'commonresources')
    kinds, first, places, tex, textures = [], {}, [], {}, []
    todo = [(effect, pos, 0.0, g, number) for effect, pos, g, number in glints(msb)]
    todo += [(SACK, (0.0, -900.0, 0.0), 0.0, (0xFFFFFFFF,) * 4, DROPPED + i) for i in range(12)]      # on what the player drops: engine/event.lua puts them there
    for e in msb.sections['EVENT_PARAM_ST']:
        if msb._i(e + 8) != 2:
            continue
        b, d = e + msb._i(e + 16), e + msb._i(e + 20)
        (part, point, entity), effect = (msb._i(b + 4 * k) for k in range(3)), msb._i(d + 4)
        p = msb.points[point] if 0 <= point < len(msb.points) else None
        todo.append((effect, p and p['pos'], p and p['rot'][1], msb.groups(msb.parts[part])[0] if 0 <= part < len(msb.parts) else (0xFFFFFFFF,) * 4, max(entity, 0)))
    for effect, pos, yaw, g, number in todo:                 # number: what event scripts call it, 0 if they do not
        if effect not in first:
            first[effect] = (len(kinds), 0)
            f = 'f%07d.ffx' % effect
            try:
                fx = Effect(bank[f])
                found = emitters(fx.params) + emitters(fx.params2) + [x for s in fx.states for _, p in s for x in emitters(p)]
            except (KeyError, ValueError) as x:
                print('left out:', effect, x)
                continue
            if effect == SACK:
                thing, model = sack(bank)
                found.append(thing)
            camera = any(a == 104 for s in fx.states for a, _ in s)      # goes with the camera
            for k in found:
                if k['tex'] not in tex:
                    tex[k['tex']] = len(textures)
                    textures.append(sf.Tpf(bank['s%04d.tpf' % k['tex']]).textures[0])
                if k['blend'] == 0 and sf.TPF_BC.get(textures[tex[k['tex']]]['format']) == 1:
                    k['blend'] = 4                       # no transparency, black around: it can only be light
                kinds.append({**k, 'camera': camera})
            first[effect] = (first[effect][0], len(found))
            print(effect, [(k['tex'], k['most'], k.get('near'), k['far'], k.get('lit')) for k in found])
        if first[effect][1] and pos:
            places.append((*pos, np.radians(yaw), *first[effect], *g, number, effect))
    global spell, once
    table, same = [], {}
    once = True
    shown = {}
    for effect in sorted({t[0] for t in todo if t[4]}):      # what is there once, when a script shows it
        f = 'f%07d.ffx' % effect
        if f in bank and Effect(bank[f]).params:
            found = bursts(Effect(bank[f]).params, bank)
            if found:
                shown[effect] = [{**k, 'far': 80.0} for k in found]
    once = False
    scene = {**SCENE.get(name, {}), **SPELLS}
    for effect in sorted({*wanted(name), *scene, *shown}):
        spell = effect in SPELLS
        f = 'f%07d.ffx' % effect
        if f not in bank:
            continue
        found = shown.get(effect) or bursts([(31, (effect, []))], bank, lasts=LONG if effect in LASTING else scene.get(effect, 0))
        if not found:
            continue
        if effect == 21112:                                  # comes out all over the body (79): sfx_body. The original bends and gathers the light
            # behind it; here it shines itself, how many and how bright is tuned to the PC build's pictures
            found = [{**k, 'count': k['count'] * 6, 'most': k['most'] * 6, 'lit': -1.0, 'col': k['col'] * VEIL} for k in found]
        key = repr(found)
        if key not in same:
            same[key] = (len(kinds), len(found))
            for k in found:
                if k['tex'] not in tex:
                    tex[k['tex']] = len(textures)
                    textures.append(sf.Tpf(bank['s%04d.tpf' % k['tex']]).textures[0])
                if k['blend'] != 4 and sf.TPF_BC.get(textures[tex[k['tex']]]['format']) == 1 and k['shape'] != 1:
                    k['blend'] = 4
                kinds.append(k)
            print(effect, [(('puffs', 'streaks', 'blade', 'stones', 'circling')[k['shape']], k['tex'], k['count'], round(k['life'], 2)) for k in found])
        table.append((effect, *same[key]))
    def letters(params):
        for t, v in params:
            if t in (31, 32) and v[0]:
                yield from [([y for _, y in v[1]])] if v[0] == 71 else letters(v[1])
    look = next(x for s in Effect(bank['f%07d.ffx' % SIGN]).states for _, p in s for x in letters(p))
    tex[look[1]] = tex.get(look[1], len(textures))
    if tex[look[1]] == len(textures):
        textures.append(sf.Tpf(bank['s%04d.tpf' % look[1]]).textures[0])
    life = float(look[3])
    table = sorted([*table, (SIGN, len(kinds), 1)])
    how = mtd_int(read(os.path.join(GAME, 'MTD', 'SFX', 's[blood_letter].mtd')), 'g_BlendMode')      # the effect leaves it to the material: 4, light
    kinds.append(dict(tex=look[1], blend=look[5] or how, cols=look[6], frames=look[7], life=life, count=1, most=1, w=curve(look[10], life), h=curve(look[11], life), col=curve(look[12], life), offset=(0, 0, 0)))
    head, blob = bytearray(), bytearray()
    for t in textures:
        head += struct.pack('<2H2B2x2I', t['w'], t['h'], sf.TPF_BC.get(t['format'], 0), t['mips'] or 16, len(blob), len(t['data']))
        blob += t['data'] + b'\0' * (-len(t['data']) % 16)
    out = os.path.join(REPO, 'port', 'demake', 'data', name + '.sfx')
    with open(out, 'wb') as f:
        f.write(struct.pack('<4s7I', b'DSFX', 7, len(textures), len(kinds), len(places), len(blob), len(table), len(model)) + head)
        for k in kinds:
            k = {**NONE, **k}
            f.write(struct.pack('<8I', tex[k['tex']], k['blend'], k['cols'], k['frames'], k['count'], k['most'], k['camera'], k['ball']))
            f.write(struct.pack('<23f', k['near'], k['far'], k['life'], k['interval'], *k['turn'], *k['box'], k['spread'], k['speed'], k['vary'], *k['scale'], k['pull'], k['wander'], *k['offset'], k['drag']))
            f.write(np.concatenate([k['w'], k['h'], k['frame'], k['col'].reshape(-1)]).astype('<f4').tobytes())
            t = np.linspace(0, k['life'], STEPS)
            f.write(np.asarray(k.get('fall', k['pull'] * t * t / 2), '<f4').tobytes())
            f.write(struct.pack('<2I12f', k['shape'], k['along'], k['start'], k['emit'], k['lit'], *k['turned'].reshape(-1)) + k['birth'].astype('<f4').tobytes())
            f.write(struct.pack('<3f', k['sink'], k['each'], k['until']) + np.asarray(k['orbit'], '<f4').tobytes())
        for p in places:
            f.write(struct.pack('<4f2I4I2i', *p[:-1], p[-1] if p[-1] in shown else 0))
        f.write(b''.join(struct.pack('<3i', *t) for t in table))
        f.write(blob)
        f.write(model.tobytes())
    print('%s: %d emitters, %d places, %d effects to set off, textures %s, %.2f MB' % (out, len(kinds), len(places), len(table), [(t['name'], t['w'], t['h'], t['format'], t['mips']) for t in textures], os.path.getsize(out) / 1048576))


if __name__ == '__main__':
    main(sys.argv[1])
