"""The sounds a map section can need, from the game's sound banks
  port/venv/Scripts/python tools/demake/convert_snd.py m08_00_00_00          after convert_hit.py and the section's .pop and .obj files
  port/venv/Scripts/python tools/demake/convert_snd.py title                  the start screen's
Writes port/demake/data/<name>.snd (engine/snd.c; git-ignored: it holds the user's game data, never share it). Needs ffmpeg for the music.

How the game names its sounds, read off the files (docs/NOTES.md): an animation's event 128 says (kind, number).
  kind 1 the sound c<number>, 5 s<number>, 8 a foot: c<number> with the floor's material as its last two digits, 9 armour: c<number + material>, 10 g<number>
  f: the menus': 0 the cursor moves, 100 accepted, 200 back, 999999999 the start screen's button
  a blow that lands: z<weapon 3><slash, blow, thrust 2><strong 1>0<what is hit 2>; a thing that breaks: o<model><4 digits>
"""
import os, struct, subprocess, sys
import numpy as np
import mosb
from anim import entries
from convert_hit import PART
from convert_sfx import spell_sounds
from convert_chr import CLASSES, NPC, Moves, armed, general, npc_name, tae, held
from mapstats import GAME, REPO, read
from msb import Msb
from params import load_bnd

DATA = os.path.join(REPO, 'port', 'demake', 'data')
MUSIC = {'m08_01_00_00': 'm080100000'}                       # the Vanguard's
SCENE = {'m08_00_00_00': ['v08000010%d' % i for i in range(1, 5)] + ['c000001021', 'v080000001'],      # the walk in the fog: voices, steps, what sounds all through it
         'm08_02_00_00': ['c605004000', 'c605004200', 'c605005000', 'c605005100', 'c605005200', 'p605000001', 's000007800']}      # the Dragon God strikes the player
TUNES = {'v080000001'}                                       # long and in stereo: kept as music
BLOCK = 1024


def music(data):
    """ATRAC3+ -> 4-bit ADPCM in blocks, samples, loop. The loop's numbers in the file count from before the first sample"""
    loop, o = (0, 0), 12
    while o + 8 <= len(data):
        kind, size = data[o:o + 4], struct.unpack_from('<I', data, o + 4)[0]
        if kind == b'fact':
            samples, _, skip = struct.unpack_from('<3I', data, o + 8)
        if kind == b'smpl':
            loop = struct.unpack_from('<2I', data, o + 8 + 44)
        o += 8 + size + (size & 1)
    out = subprocess.run(['ffmpeg', '-v', 'error', '-i', '-', '-c:a', 'adpcm_ima_wav', '-block_size', str(BLOCK), '-f', 'wav', '-'], input=data, capture_output=True, check=True).stdout
    return out[out.index(b'data') + 8:], samples, (loop[0] - skip, min(loop[1] - skip + 1, samples)) if loop[1] else (0, 0)


def voice(data):
    """ATRAC3+ -> 16-bit samples for one ear, 32 kHz: played like any other sound"""
    out = subprocess.run(['ffmpeg', '-v', 'error', '-i', '-', '-ac', '1', '-ar', '32000', '-f', 's16le', '-'], input=data, capture_output=True, check=True).stdout
    return out, len(out) // 2


def needs(name):
    """the banks of a section, the names of what it can need, the places that sound, what armour and skins are made of"""
    if name == 'title':
        return [mosb.Bank('ds_se_main')], {'f%09d' % n for n in (0, 100, 200, 999999999)}, [], {}
    P = load_bnd('GAMEPARAM/gameparamna.parambnd')
    msb = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', name + '.msb')))
    d = open(os.path.join(DATA, name + '.dhit'), 'rb').read()
    _, parts, tris = struct.unpack_from('<3I', d, 4)
    s = np.frombuffer(d, np.dtype([('x', 'V50'), ('surface', '<u2')]), tris, 40 + parts * PART.size)['surface']
    floors = sorted({int(x) % 100 for x in np.unique(s & 255)} | {1})
    lines = open(os.path.join(DATA, name + '.pop')).read().split('\n')
    foes = sorted({l.split()[0] for l in lines if l.split()} & set(NPC))
    things = sorted({l.split()[0] for l in open(os.path.join(DATA, name + '.obj'))})
    banks = [mosb.Bank(n) for n in ['ds_se_main', 'ds_se_m08', 'ds_bgm_m08'] + sorted({'ds_se_' + f[:5] for f in foes})]
    material = {'p%d' % k: P['EquipParamProtector'][1][P['CharaInitParam'][1][c]['equip_Armer']]['defenseMaterial'] for k, c in enumerate(CLASSES)}
    material.update({f: P['NpcParam'][1][NPC[f]]['material'] for f in foes})
    want, moves = set(), Moves()
    for who, m in material.items():
        if who[0] == 'p':
            lists = [ev for _, ev in (*general(moves).values(), *armed(held(P, int(who[1])), moves).values())]
        else:
            lists = [ev for n, d in entries(who[:5], who[:5] + '.anibnd').items() if n.endswith('.tae') for ev in tae(d).values()]
        for ev in lists:
            if ev:
                for t, _, _, (kind, n, *_) in ev:
                    if t == 130 and kind == 1 or t == 128 and kind == 1:
                        want.add('c%09d' % n)
                    elif t == 128 and kind == 5:
                        want.add('s%09d' % n)
                    elif t == 128 and kind == 8:
                        want |= {'c%09d' % (n // 100 * 100 + f) for f in floors} | {'c%09d' % n}
                    elif t == 128 and kind == 10:
                        want.add('g%09d' % n)
                    elif t == 128 and kind == 9:
                        want.add('c%09d' % (n // 100 * 100 + m))
    for m in set(material.values()) | {50} | {f % 100 for f in floors}:      # 50: a metal shield; what walls and floors are made of
        want |= {'z%03d%02d%d0%02d' % (a, b, c, m) for a, b in ((0, 0), (0, 1), (0, 2), (5, 0)) for c in (0, 1)}
    for k in range(len(CLASSES)):                            # spells: the sound in the file of the flying and of the hitting effect, and what their hits say
        for i in (P['CharaInitParam'][1][CLASSES[k]]['equip_Spell_0%d' % n] for n in (1, 2)):
            b = P['Bullet'][1].get(P['BehaviorParam'][1].get(i, {}).get('bulletParamId')) if i > 0 and P['BehaviorParam'][1][i]['refType'] == 1 else None
            if b:
                want |= {'s%09d' % n for e in (b['sfxId_Bullet'], b['sfxId_Hit']) for n in spell_sounds(e)}
                want |= {'z%03d00%d0%02d' % (b['Material_AttackMaterial'], c, m) for c in (0, 1) for m in {*material.values(), 50, *(f % 100 for f in floors)}}
    want |= {'o%s00000' % t[1:] for t in things}
    places = []
    for e in msb.sections['EVENT_PARAM_ST']:
        if msb._i(e + 8) != 1:
            continue
        b, w = e + msb._i(e + 16), e + msb._i(e + 20)
        point, kind, number = msb._i(b + 4), msb._i(w + 4), msb._i(w + 8)
        p, at = msb.points[point], msb.sections['POINT_PARAM_ST'][point]
        size, o = [0.0] * 3, msb._i(at + 0x30)
        if p['shape'] == 5:                                  # a box, its place is the middle of its floor: width, depth, height
            size = struct.unpack_from('>3f', msb.d, at + o)
        elif p['shape'] == 2:
            size = [struct.unpack_from('>f', msb.d, at + o)[0], -1.0, 0.0]
        cue = ('a' if kind == 0 else 's') + '%09d' % number
        key = (cue, tuple(round(x, 2) for x in p['pos']))
        if key not in [k for k, _ in places]:                # m08_01 has one fire twice
            places.append((key, (*p['pos'], np.radians(p['rot'][1]), *size)))
        want.add(cue)
    if name in SCENE:
        want |= {*SCENE[name], *('c%09d' % m for k, m in material.items() if k[0] == 'p')}       # and the armour's
    if name in MUSIC:
        want.add(MUSIC[name])
    want |= {'f000000100', 'f000000200'}                    # the menu's: accepted, back
    return banks, want, places, material


def main(name):
    banks, want, places, material = needs(name)
    # only what the banks have; sounds made silent there (volume or recording) are left out
    cues, sounds, tracks, waves, refs, number, blob = [], [], [], [], [], {}, bytearray()
    for c in sorted(want):
        b = next((b for b in banks if c in b.cues), None)
        if not b:
            continue
        mine = []
        for i in b.cues[c]['sounds']:
            v = b.sounds[i]
            if v['volume'] < 0.001:
                continue
            first = len(tracks)
            for t in v['tracks']:
                use = []
                for w in t:
                    if (id(b), w) not in number:
                        raw = b.waves[w]
                        if raw[:4] == b'RIFF' and c[0] == 'v' and c not in TUNES:
                            (x, n), form, rate, loop = voice(raw), 0, 32000, (0, 0)
                        elif raw[:4] == b'RIFF':
                            x, n, loop = music(raw)
                            form, rate = 1, 48000
                        else:
                            x, rate, loop = mosb.vag(raw)
                            form, n, loop = 0, len(x), loop or (0, 0)
                            x = None if abs(x).max() < 10 else np.round(x).astype('<i2').tobytes()
                        number[id(b), w] = None if x is None else len(waves)
                        if x is not None:
                            waves.append((len(blob), n, rate, *loop, form))
                            blob += x + b'\0' * (-len(x) % 16)
                    if number[id(b), w] is not None:
                        use.append(number[id(b), w])
                if use:
                    tracks.append((len(refs), len(use)))
                    refs += use
            if len(tracks) > first:
                mine.append((v['volume'], 2 ** (v['pitch'] / 12), first, len(tracks) - first))
        if mine:
            cues.append((ord(c[0]), int(c[1:]), len(sounds), len(mine), b.cues[c]['map'][4]))
            sounds += mine
    index = {(c[0], c[1]): i for i, c in enumerate(cues)}
    places = [(index[ord(k[0][0]), int(k[0][1:])], *v) for k, v in places if (ord(k[0][0]), int(k[0][1:])) in index]
    cues_by = sorted(range(len(cues)), key=lambda i: cues[i][:2])
    assert cues_by == list(range(len(cues)))                 # the engine looks them up by halves
    out = os.path.join(DATA, name + '.snd')
    refs += [0] * (len(refs) % 2)
    with open(out, 'wb') as f:
        f.write(struct.pack('<4s9I', b'DSND', 1, len(cues), len(sounds), len(tracks), len(refs), len(waves), len(places), len(material), len(blob)))
        for c in cues:
            f.write(struct.pack('<4If', *c))
        for v in sounds:
            f.write(struct.pack('<2f2I', *v))
        for t in tracks:
            f.write(struct.pack('<2I', *t))
        f.write(np.array(refs, '<u2').tobytes())
        for w in waves:
            f.write(struct.pack('<6I', *w))
        for p in places:
            f.write(struct.pack('<I7f', *p))
        for k, m in material.items():
            f.write(struct.pack('<8sI', k.encode(), m))
        f.write(blob)
    print('%s: %d of %d cues, %d recordings, %d places, materials %s, %.2f MB' % (out, len(cues), len(want), len(waves), len(places), material, os.path.getsize(out) / 1048576))
    missing = sorted(want - {'%c%09d' % c[:2] for c in cues})
    print('not there or silent:', ' '.join(missing))


if __name__ == '__main__':
    main(sys.argv[1])
