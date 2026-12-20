"""The player's face (FACEGEN): a head whose shape and colours are sums of 50 known changes each (FaceGen's EGM and EGT files), with the numbers from FaceGenParam.
Checked against the finished face in the PC build's memory: the shape agrees to 0.001 mm (docs/NOTES.md)."""
import io, os, struct
import numpy as np
from PIL import Image
from mapstats import GAME, read, sf

SIDE, MODES = 128, 50
DEFAULT = {'m': 7, 'f': 2}                                   # FaceGenParam: what the original's character creation begins with


def pixels(t):
    """a DXT texture -> (height, width, 4)"""
    bc, w, h = sf.TPF_BC[t['format']], t['w'], t['h']
    n = ((w + 3) // 4) * ((h + 3) // 4) * (8 if bc == 1 else 16)
    d = b'DDS ' + struct.pack('<7I44x', 124, 0x81007, h, w, n, 0, 1) + struct.pack('<2I4s5I', 32, 4, {1: b'DXT1', 2: b'DXT3', 3: b'DXT5'}[bc], 0, 0, 0, 0, 0) + struct.pack('<5I', 0x1000, 0, 0, 0, 0)
    return np.array(Image.open(io.BytesIO(d + t['data'][:n])).convert('RGBA'))


def blocks(a):
    """(height, width, 3) -> DXT1: both ends of each block along its colours' main direction"""
    h, w = a.shape[:2]
    p = a[..., :3].astype(float).reshape(h // 4, 4, w // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3)
    m = p.mean(1, keepdims=True)
    q = p - m
    axis = np.linalg.eigh(np.einsum('nki,nkj->nij', q, q))[1][:, :, 2]
    t = np.einsum('nki,ni->nk', q, axis)
    ends = [np.clip(m[:, 0] + axis * t.max(1)[:, None], 0, 255), np.clip(m[:, 0] + axis * t.min(1)[:, None], 0, 255)]
    c = [np.round(e * [31 / 255, 63 / 255, 31 / 255]).astype(int) @ [2048, 32, 1] for e in ends]
    c0, c1 = np.maximum(*c), np.minimum(*c)
    full = lambda v: np.stack([(v >> 11) * 255 / 31, (v >> 5 & 63) * 255 / 63, (v & 31) * 255 / 31], 1)
    e0, e1 = full(c0), full(c1)
    table = np.stack([e0, e1, (2 * e0 + e1) / 3, (e0 + 2 * e1) / 3], 1)
    best = ((p[:, :, None] - table[:, None]) ** 2).sum(-1).argmin(2)
    best[c0 == c1] = 0                                       # equal ends mean something else
    bits = (best << 2 * np.arange(16)).sum(1)
    out = np.zeros(len(p), np.dtype([('a', '<u2'), ('b', '<u2'), ('i', '<u4')]))
    out['a'], out['b'], out['i'] = c0, c1, bits
    return out.tobytes()


def texture(name, a):
    """-> a texture like those of sf.Tpf, with its smaller sizes"""
    data, mips, (h, w) = b'', 0, a.shape[:2]
    b = a[..., :3].astype(float)
    while True:
        data += blocks(b)
        mips += 1
        if min(b.shape[:2]) <= 4:                            # the last ones are part of a block of the same size
            for _ in range(2):
                data += blocks(np.broadcast_to(b.mean((0, 1)), (4, 4, 3)))
                mips += 1
            break
        b = b.reshape(b.shape[0] // 2, 2, b.shape[1] // 2, 2, 3).mean((1, 3))
    return dict(name=name, w=w, h=h, format=next(k for k, v in sf.TPF_BC.items() if v == 1), mips=mips, data=data)


def sample(t, uv):
    """nearest blend of four pixels, repeating"""
    h, w = t.shape[:2]
    x, y = uv[..., 0] * w - .5, uv[..., 1] * h - .5
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = (x - i)[..., None], (y - j)[..., None]
    g = lambda a, b: t[b % h, a % w].astype(float)
    return (g(i, j) * (1 - fx) + g(i + 1, j) * fx) * (1 - fy) + (g(i, j + 1) * (1 - fx) + g(i + 1, j + 1) * fx) * fy


def bake(size, tris, uv1, uv2, share, a, b):
    """The original mixes two pictures, each with its own places on the model, by a share per corner. Here it becomes one, laid out like the first"""
    out, done = sample(a, np.stack(np.meshgrid((np.arange(size) + .5) / size, (np.arange(size) + .5) / size), -1)), np.zeros((size, size), bool)
    for t in tris:
        if share[t].max() == 0:
            continue
        p = uv1[t] * size
        x0, y0 = np.maximum(np.floor(p.min(0)).astype(int) - 1, 0)
        x1, y1 = np.minimum(np.ceil(p.max(0)).astype(int) + 1, size)
        m = np.array([p[1] - p[0], p[2] - p[0]]).T
        if x1 <= x0 or y1 <= y0 or abs(np.linalg.det(m)) < 1e-9:
            continue
        g = np.stack(np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5), -1)
        k = (g - p[0]) @ np.linalg.inv(m).T
        k = np.concatenate([1 - k.sum(-1, keepdims=True), k], -1)
        inside = (k > -.001).all(-1)
        near = (k > -.35).all(-1) & ~done[y0:y1, x0:x1]      # a little over the edge, so that no seam shows
        do = inside | near
        k = np.clip(k, 0, 1)
        k /= k.sum(-1, keepdims=True)
        s = (k @ share[t])[..., None]
        at = np.stack([g[..., 0], g[..., 1]], -1) / size
        new = sample(a, at) * (1 - s) + sample(b, k @ uv2[t]) * s
        out[y0:y1, x0:x1][do] = new[do]
        done[y0:y1, x0:x1] |= inside
    return np.clip(out, 0, 255)


def files():
    """-> the files of FACEGEN, its pictures"""
    f = {e['name'].split('\\')[-1]: e['data'] for e in sf.Bnd3(read(os.path.join(GAME, 'FACEGEN', 'facegen.fgbnd'))).entries}
    return f, {t['name'].lower(): t for t in sf.Tpf(f['facegen.tpf']).textures}


def changes(f):
    """-> the head's points as they are, (points, 3); the known changes of its shape, (modes, points, 3) whole numbers and what each mode's are worth;
    those of its colours, (modes, side, side, 3), and their worth; the colours as they are. z points back, as in the models"""
    d, n = f['face.egmbe'], struct.unpack_from('>I', f['face.egmbe'], 8)[0]
    at = [64 + i * (4 + 6 * n) for i in range(MODES)]
    shape, worth = np.array([np.frombuffer(d, '>i2', 3 * n, k + 4).reshape(-1, 3) for k in at]) * [1, 1, -1], np.array([struct.unpack_from('>f', d, k)[0] for k in at])
    plain = np.frombuffer(f['face.tribe'], '>f4', 3 * n, 64).reshape(-1, 3) * [1, 1, -1]
    d, n = f['face.egtbe'], SIDE * SIDE
    at = [64 + i * (4 + 3 * n) for i in range(MODES)]
    colour, worth2 = np.array([np.frombuffer(d, 'i1', 3 * n, k + 4).reshape(3, SIDE, SIDE) for k in at]).transpose(0, 2, 3, 1), np.array([struct.unpack_from('>f', d, k)[0] for k in at])
    return plain, shape, worth, colour, worth2, np.array(Image.open(io.BytesIO(f['face.bmp'])).convert('RGB'))


def numbers(row, what):
    """what: Geo or Tex"""
    return (np.array([row['face%sData%02d' % (what, k)] for k in range(MODES)], float) - 127.5) / 12.75


def corners(fl, plain, moved=None):
    """the model's points -> (all of them, triangles, which of the changes' points each is). moved: moves them in the model, too"""
    from convert_map import strip_to_list
    verts, tris, which, at = [], [], [], 0
    for me in fl.meshes:
        buf = me['vbufs']['buffers'][0]
        size = fl.materials[me['material']]['layouts'][buf['layout']]['size']
        raw = np.frombuffer(buf['data'], np.uint8).reshape(-1, size).copy()
        pos = raw[:, :12].copy().view('>f4').astype(float)
        near = np.concatenate([((plain - p) ** 2).sum(1).argmin(keepdims=True) for p in pos])
        if abs(plain[near] - pos).max() > 1e-4:
            raise ValueError('the head does not fit its changes')
        if moved is not None:
            raw[:, :12] = (pos + moved[near]).astype('>f4').view(np.uint8).reshape(-1, 12)
            buf['data'] = raw.tobytes()
        verts.append(raw)
        tris.append(strip_to_list(me['indices']).reshape(-1, 3) + at)
        which.append(near)
        at += len(raw)
    return np.concatenate(verts), np.concatenate(tris), which


def head(row):
    """row of FaceGenParam -> (model, its textures, the change of the skin's colour that the rest of the body follows)"""
    f, tex = files()
    fl = sf.Flver0(f['face.flver'])
    plain, shape, worth, colour, worth2, bmp = changes(f)
    moved = np.tensordot(numbers(row, 'Geo') * worth, shape, 1)
    change = np.tensordot(numbers(row, 'Tex') * worth2, colour, 1)
    made = np.clip(bmp + change, 0, 255)
    tint = np.concatenate([change[:4, 17:21], change[:4, 106:110]]).mean((0, 1))      # at the top of the forehead: within 1.3 of 255 of the original's number
    raw, tris, _ = corners(fl, plain, moved)
    uv = raw[:, 32:40].copy().view('>i2') / 1024
    share = raw[:, 31] / 255
    size = 256
    skin = bake(size, tris, uv[:, :2], uv[:, 2:], share, made, pixels(tex['fg_face_org'])[..., :3] + tint)
    gloss = bake(size, tris, uv[:, :2], uv[:, 2:], share, pixels(tex['fg_face_s'])[..., :3], pixels(tex['fg_face_org_s'])[..., :3])
    return fl, {'face': texture('face', skin), 'fg_face_s': texture('fg_face_s', gloss), 'flat': tex['fg_face_n']}, tint


def tinted(t, tint):
    """the body's skin follows the face"""
    return texture(t['name'], np.clip(pixels(t)[..., :3] + tint, 0, 255))
