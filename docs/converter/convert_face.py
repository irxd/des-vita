"""Edit Appearance: what a face can be, for engine/face.c, and the hair.
  port/venv/Scripts/python tools/demake/convert_face.py       -> port/demake/data/face.dat and hair_<m|f><model>.dchr (git-ignored: the user's game data)
The pages and sliders are the original's. Which of FaceGen's controls (si.ctl) each one is, and how far it goes, was measured on the PC build (docs/NOTES.md).
"""
import os, struct
import numpy as np
import face
from convert_chr import CLASSES, hairdo, write
from mapstats import GAME, REPO, sf
from params import load_bnd

VERSION, MODES = 2, face.MODES
# page: (text of its name, line of the list, text of its first slider, the controls: G shape, T colour, how far each goes, of 255; '': all of it)
PAGES = [
    (35210, 0, 36000, 'G19 G20 G21 G22 G23 G24 G25', '32-223 32-223 96-223 96-223 32-223 32-223 64-223'),
    (35211, 0, 36100, 'T31 T32 T33 T34 T35 T30 T6', ''),
    (35230, 1, 36200, 'G26 G27 G28 G54 G55 G56 G57', '96-175 65-255 48-191 32-191 48-191 48-191 48-191'),
    (35250, 2, 36300, 'G0 G1 G2', '32-223 32-223 32-223'),
    (35251, 2, 36400, 'T9 T10 T11 T12 T13 T14 T15', ''),
    (35270, 3, 36500, 'G15 G16 G17 G18 T22 T23 T24', '32-191 32-191 32-191 32-191 0-255 0-255 0-255'),
    (35271, 3, 36600, 'T7 T8 T18 T19 T20 T21', ''),
    (35290, 4, 36700, 'G46 G47 G48 G49 G53 G58 G59', '32-191 32-191 64-199 64-244 32-191 32-191 64-223'),
    (35291, 4, 36800, 'G50 G51 G52 T29', '32-191 32-191 32-223 32-242'),
    (35310, 5, 36900, 'G3 G4 G5 G6 G7 T28', '32-191 32-159 32-159 64-159 64-223 0-255'),
    (35330, 6, 37000, 'G34 G35 G36 G37 G38 G39', '32-223 32-223 32-223 32-255 32-223 32-223'),
    (35331, 6, 37100, 'G40 G41 G42 G43 G44 G45', '32-223 32-223 32-223 32-223 32-223 32-255'),
    (35332, 6, 37200, 'T25 T26 T27', ''),
    (35350, 7, 37300, 'G8 G9 G30 G11 G12 G13 G14', '64-191 64-191 32-255 32-191 48-191 64-223 64-191'),
    (35351, 7, 37400, 'G30 G31 G32 G33', '32-191 56-191 32-191 32-191'),
    (35352, 7, 37500, 'T0 T1 T2 T3 T4 T5', ''),
    (35208, 8, 37600, '', '')]                                   # the last: red, green, blue of the hair
FIRST = {'m': 2, 'f': 7}                                     # which of them a new character has
# Another origin moves the face among the four of them and the average of all, to about here (how far on the way from the other one, -1: at its
# middle): everyone, South, East, North, West. Means of 11 changes measured on the PC build; its exact rule is not known, see docs/NOTES.md
MOVES = [{0: -1.012, 2: -1.009, 3: -.730, 4: -.787}, {0: -.988, 1: -1.076, 3: -.532, 4: -.662}, {0: -.936, 1: -.974, 2: -.893, 4: -.607}, {0: -.977, 1: -1.076, 2: -.852, 3: -.564}]
STYLES = {'m': [0, 1, 2, 3, 4, 5, 7, 8, 9], 'f': [0, 1, 2, 3, 4, 5, 7, 8, 9]}      # the menu's order: numbers of hair models


def controls(d):
    """si.ctl, big-endian -> (shape controls, colour controls, the numbers behind them)"""
    at, out = 32, []
    for width in (50, 30, 50, 30):                           # symmetric and asymmetric shape, the same for the colour
        n, = struct.unpack_from('>I', d, at)
        at += 4
        rows = []
        for _ in range(n):
            rows.append(np.frombuffer(d, '>f4', width, at).astype(float))
            at += 4 * width + 4 + struct.unpack_from('>I', d, at + 4 * width)[0]
        out.append(rows)
    return out[0], out[2], np.frombuffer(d, '>f4', (len(d) - at) // 4, at).astype(float)


def main():
    files, _ = face.files()
    G, T, x = controls(next(d for n, d in files.items() if n.endswith('ctlbe')))
    traits = x[:204].reshape(4, 51)[[0, 2, 1, 3]]            # the file: age of shape and colour, sex of both -> shape: age, sex; colour
    people = x[1020 + 2020:].reshape(5, 15100)[1:]           # the first is everyone together
    if abs(people[:, 100:10100] - people[0, 100:10100]).max() > 0:
        raise ValueError('the origins differ in more than their means')
    between = dict(zip([(i, j) for i in range(5) for j in range(5) if i != j], x[1020:3040].reshape(20, 101)))
    moves = []
    for k, to in enumerate(MOVES):
        w = np.array([between[k + 1, q] for q in to])
        back = np.linalg.solve(w[:, :100] @ w[:, :100].T, w[:, :100])        # what changes one of the four distances alone
        moves += [w[:, :100], w[:, 100] - list(to.values()), back]
    P = load_bnd('GAMEPARAM/gameparamna.parambnd')
    looks, armour, colours = P['FaceGenParam'][1], P['EquipParamProtector'][1], P['MenuColorTableParam'][1]
    sliders, pages = [], []
    for k, (name, item, text, which, far) in enumerate(PAGES):
        pages.append((name, item))
        limits = [tuple(map(int, f.split('-'))) for f in far.split()] or [(0, 255)] * 7
        for i, c in enumerate(which.split()):
            v = (G if c[0] == 'G' else T)[int(c[1:])]
            if abs(np.linalg.norm(v) - 1) > 1e-3:
                raise ValueError('a control of another length')
            sliders.append(struct.pack('<3i2f50f', k, text + 10 * i, int(c[0] == 'T'), *limits[i], *v))
    under = []
    for c in CLASSES:
        who = P['CharaInitParam'][1][c]
        worn = [armour[who['equip_' + s]] for s in ('Helm', 'Armer', 'Gaunt', 'Leg')]
        under.append(sum(2 << k for k in range(30) if any(a.get('invisibleFlag%02d' % k) for a in worn)))      # see hairdo
    first = [bytes([looks[face.DEFAULT[s]]['face%sData%02d' % (w, k)] for w in ('Geo', 'Tex') for k in range(MODES)] +
                   [FIRST[s], *(looks[face.DEFAULT[s]]['hairColor_%s ' % c] for c in 'RGB')]) for s in 'mf']
    plain, shape, worth, colour, worth2, bmp = face.changes(files)
    fl = sf.Flver0(files['face.flver'])
    raw, tris, which = face.corners(fl, plain)
    uv, share = raw[:, 32:40].copy().view('>i2') / 1024, raw[:, 31] / 255
    size, side = 256, np.ones((face.SIDE, face.SIDE, 3))
    tex = face.files()[1]
    follow = face.bake(size, tris, uv[:, :2], uv[:, 2:], share, side * 0, side * 255)[..., 0]
    base = face.bake(size, tris, uv[:, :2], uv[:, 2:], share, bmp, face.pixels(tex['fg_face_org'])[..., :3])
    out = os.path.join(REPO, 'port', 'demake', 'data', 'face.dat')
    corner = np.concatenate(which).astype('<u2')
    with open(out, 'wb') as f:
        f.write(struct.pack('<4s5I', b'DFAC', VERSION, len(plain), len(corner), len(sliders), len(pages)) + struct.pack('<10I', *under))
        f.write(struct.pack('<4H', *(len(w) for w in which), 0))
        f.write(traits.astype('<f4').tobytes() + people[:, :100].astype('<f4').tobytes() + people[0, 100:10100].astype('<f4').tobytes())
        f.write(b''.join(m.astype('<f4').tobytes() for m in moves))
        for k, s in enumerate('mf'):
            for m in STYLES[s]:
                f.write(struct.pack('<2i', m, 500000 + 1000 * k + 100 * m))
        f.write(b''.join(first) + b''.join(bytes([colours[36901 + i][c] for c in 'rgb'] + [0]) for i in range(7)))
        f.write(worth.astype('<f4').tobytes() + worth2.astype('<f4').tobytes())
        f.write(b''.join(sliders) + b''.join(struct.pack('<2i', *p) for p in pages) + corner.tobytes() + b'\0\0' * (len(corner) % 2))
        f.write(plain.astype('<f4').tobytes() + shape.astype('<i2').tobytes() + colour.astype('i1').tobytes())
        f.write(np.round(base).astype('u1').tobytes() + np.round(follow).astype('u1').tobytes())
    print('%s: %d points, %d corners, %d sliders, %.1f MB' % (out, len(plain), len(corner), len(sliders), os.path.getsize(out) / 1048576))
    for s in 'mf':
        for m in STYLES[s]:
            o = hairdo(s, m)
            if o.mesh:                                       # a shaved head has none
                write('hair_%s%d' % (s, m), o, {}, {})


if __name__ == '__main__':
    main()
