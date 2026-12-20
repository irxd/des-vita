"""Skeletons and animations of characters (Havok 5.5.0 packfiles).
  port/venv/Scripts/python tools/demake/anim.py c0000_a0x a00_0200     prints one animation's numbers
  port/venv/Scripts/python tools/demake/anim.py --check                decodes every animation of c0000 and c2000

Wavelet animations, worked out from the files themselves: a little-endian buffer holds one u16 per track (what is
fixed, what is the default, what moves), the fixed values, then per moving value an offset and a scale. Poses come in
blocks of 8. Each moving value stores 8 coefficients of a 5/3 wavelet: one byte marks the zero ones, the others
take 12 or 16 bits, low bits first, and mean offset + scale * n / (2^bits - 1). Every rotation that moves in all four
numbers comes out with length 1, which is how the format was checked.
"""
import os, struct, sys
import numpy as np
from hkx import Hkx
from mapstats import GAME, read, sf

# coefficients [average, d1, d2 x2, d3 x4] -> 8 poses: the 5/3 wavelet with mirrored ends, undone
UNWAVE = np.array([[16, -8, -8, 0, -8, 0, 0, 0], [16, -4, 1, -1, 10, -2, 0, 0], [16, 0, 10, -2, -4, -4, 0, 0],
                   [16, 4, 3, -3, -2, 12, -2, 0], [16, 8, -4, -4, 0, -4, -4, 0], [16, 8, -4, 4, 0, -2, 12, -2],
                   [16, 8, -4, 12, 0, 0, -4, -4], [16, 8, -4, 12, 0, 0, -4, 12]]) / 16
IDENTITY = np.array([0, 0, 0, 0, 0, 0, 1, 1, 1, 1.0])        # a track: translation 3, rotation 4 (x y z w), scale 3


class Skeleton:
    def __init__(self, data):
        h = Hkx(data)
        o = next(o for o, c in h.objects if c == 'hkaSkeleton')
        p, n = h.array(o + 4)
        self.parent = np.frombuffer(h.d, '>i2', n, p).astype(int)
        b, _ = h.array(o + 12)
        self.names = []
        for i in range(n):
            s = h.ptr[h.ptr[b + 4 * i]]
            self.names.append(h.d[s:h.d.index(b'\0', s)].decode('shift_jis'))
        r, m = h.array(o + 20)
        self.rest = qs(h.d, r, n)


def qs(d, at, n):
    """hkQsTransforms: translation, rotation, scale in 4 floats each -> (n, 10)"""
    return np.frombuffer(d, '>f4', 12 * n, at).reshape(n, 12)[:, [0, 1, 2, 4, 5, 6, 7, 8, 9, 10]].astype(float)


class Anim:
    """poses (n, tracks, 10) at 30 per second, bones (which bone each track moves), root (n, 4): x, y, z, turn"""

    def __init__(self, data):
        h = Hkx(data)
        o, c = next((o, c) for o, c in h.objects if c.endswith('SkeletalAnimation'))
        self.kind, self.duration, self.tracks = c, h.f32(o + 12, 1)[0], h.u32(o + 16)
        self.poses = {'hkaWaveletSkeletalAnimation': wavelet, 'hkaInterleavedSkeletalAnimation': interleaved, 'hkaDeltaCompressedSkeletalAnimation': delta}[c](h, o, self.tracks)
        b = next(o for o, c in h.objects if c == 'hkaAnimationBinding')
        p, n = next((h.array(b + w) for w in (4, 8) if h.array(b + w)[0] is not None and h.i32(b + w + 4) == self.tracks), (None, 0))
        self.bones = np.frombuffer(h.d, '>i2', n, p).astype(int) if n else np.arange(self.tracks)
        self.root = None
        for o, c in h.objects:
            if c == 'hkaDefaultAnimatedReferenceFrame':
                p, n = next(h.array(o + w) for w in range(8, 64, 4) if o + w in h.ptr)
                self.root = np.frombuffer(h.d, '>f4', 4 * n, p).reshape(n, 4).astype(float)


def interleaved(h, o, tracks):
    p, n = h.array(o + 36)
    return qs(h.d, p, n).reshape(-1, tracks, 10)


def wavelet(h, o, tracks):
    poses = h.u32(o + 0x24)
    moving, offs, scales, widths, masks, fixed, index, blocks, quant, size = struct.unpack_from('>10I', h.d, o + 0x30)
    p, n = h.array(o + 0x58)
    B = h.d[p:p + n]
    out = np.tile(IDENTITY, (poses, tracks, 1))
    cols, nf = [], 0
    for t, m in enumerate(struct.unpack_from('<%dH' % tracks, B, masks)):
        for first, n, default in ((0, 3, m >> 1 & 1), (3, 4, m >> 3 & 1), (7, 3, m >> 5 & 1)):
            for k in range(first, first + n):
                if m >> (2 * first + n + 5 - k) & 1:     # x has the highest bit of the three or four
                    cols.append((t, k))
                elif not default:
                    out[:, t, k] = struct.unpack_from('<f', B, fixed + 4 * nf)[0]
                    nf += 1
    if len(cols) != moving:
        raise ValueError('%d moving values, expected %d' % (len(cols), moving))
    if not moving:
        return full(out)
    O, S = (np.frombuffer(B, '<f4', moving, x).astype(float) for x in (offs, scales))
    W = B[widths:widths + moving]
    tt, kk = np.array(cols).T
    for b, at in enumerate(struct.unpack_from('<%dI' % blocks, B, index)):
        at += quant
        C = np.zeros((moving, 8))
        for i, w in enumerate(W):
            zero = B[at]
            keep = [j for j in range(8) if not zero >> j & 1]
            n = (len(keep) * w + 7) // 8
            v, top = int.from_bytes(B[at + 1:at + 1 + n], 'little'), (1 << w) - 1
            at += 1 + n
            for c, j in enumerate(keep):
                C[i, j] = O[i] + S[i] * (v >> c * w & top) / top
        n = min(8, poses - 8 * b)
        out[8 * b:8 * b + n, tt, kk] = (C @ UNWAVE[:n].T).T
    return full(out)


def delta(h, o, tracks):
    """The scenes' kind: masks and fixed values as above; each block of poses holds, for each moving value, the first pose as a float and then the steps
    to the next ones: offset + scale * n / (2^bits - 1), low bits first, each value's bits filled up to a byte"""
    poses, block = h.u32(o + 0x24), h.u32(o + 0x28)
    moving, offs, scales, widths, quant, size, masks, _, fixed = struct.unpack_from('>9I', h.d, o + 0x30)
    p, n = h.array(o + 0x60)
    B = h.d[p:p + n]
    out = np.tile(IDENTITY, (poses, tracks, 1))
    cols, nf = [], 0
    for t, m in enumerate(struct.unpack_from('<%dH' % tracks, B, masks)):
        for first, n, default in ((0, 3, m >> 1 & 1), (3, 4, m >> 3 & 1), (7, 3, m >> 5 & 1)):
            for k in range(first, first + n):
                if m >> (2 * first + n + 5 - k) & 1:
                    cols.append((t, k))
                elif not default:
                    out[:, t, k] = struct.unpack_from('<f', B, fixed + 4 * nf)[0]
                    nf += 1
    if len(cols) != moving:
        raise ValueError('%d moving values, expected %d' % (len(cols), moving))
    O, S = (np.frombuffer(B, '<f4', moving, x).astype(float) for x in (offs, scales))
    W, at = B[widths:widths + moving], quant
    for b in range(0, poses, block):
        n = min(block, poses - b)
        for (t, k), w, off, scale in zip(cols, W, O, S):
            first, size = struct.unpack_from('<f', B, at)[0], ((n - 1) * w + 7) // 8
            v, top = int.from_bytes(B[at + 4:at + 4 + size], 'little'), (1 << w) - 1
            out[b:b + n, t, k] = first + np.concatenate([[0], np.cumsum([off + scale * (v >> i * w & top) / top for i in range(n - 1)])])
            at += 4 + size
    return full(out)


def full(p):
    """A fixed 2 or -2 in a rotation only gives that number's sign: its size follows from the other three"""
    q = p[..., 3:7]
    mark = abs(q) > 1.5
    rest = np.sqrt(np.maximum(0, 1 - np.where(mark, 0, q ** 2).sum(-1, keepdims=True)))
    q[...] = np.where(mark, np.sign(q) * rest, q)
    return p


def qmul(a, b):
    ax, ay, az, aw = np.moveaxis(a, -1, 0)
    bx, by, bz, bw = np.moveaxis(b, -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz], -1)


def matrices(p):
    """(..., 10) -> (..., 3, 4)"""
    x, y, z, w = np.moveaxis(p[..., 3:7] / np.linalg.norm(p[..., 3:7], axis=-1, keepdims=True), -1, 0)
    m = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
                  2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                  2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1).reshape(x.shape + (3, 3))
    return np.concatenate([m * p[..., None, 7:10], p[..., :3, None]], -1)


def world(local, parent):
    """Bone-to-model matrices (..., bones, 3, 4) from local transforms (..., bones, 10)"""
    m = matrices(local)
    for i, p in enumerate(parent):
        if p >= 0:
            t = m[..., p, :, :3] @ m[..., i, :, :]
            t[..., 3] += m[..., p, :, 3]
            m[..., i, :, :] = t
    return m


def entries(chr_, bnd):
    return {e['name'].replace('/', '\\').split('\\')[-1].lower(): e['data']
            for e in sf.Bnd3(read(os.path.join(GAME, 'CHR', chr_.upper(), bnd))).entries}


def check():
    for c, files in (('c0000', ['c0000_a%dx.anibnd' % i for i in range(5)]), ('c2000', ['c2000.anibnd'])):
        count, bad, worst = {}, [], 0
        for f in files:
            for n, d in entries(c, f).items():
                if n.endswith('.hkx') and n != 'skeleton.hkx' and len(d) > 64:
                    try:
                        a = Anim(d)
                        e = abs(np.linalg.norm(a.poses[..., 3:7], axis=-1) - 1).max()
                        count[a.kind] = count.get(a.kind, 0) + 1
                        worst = max(worst, e)
                        if e > .01:
                            bad.append((n, a.kind, round(e, 3)))
                    except Exception as x:
                        bad.append((n, type(x).__name__, str(x)[:60]))
        print(c, count, 'largest error in length %.4f' % worst, 'not decoded or odd:', len(bad), bad[:12])


if __name__ == '__main__':
    if sys.argv[1] == '--check':
        check()
    else:
        a = Anim(entries(sys.argv[1][:5], sys.argv[1] + '.anibnd')[sys.argv[2] + '.hkx'])
        print(a.kind, 'poses', len(a.poses), 'tracks', a.tracks, 'duration', a.duration)
        print('root', None if a.root is None else a.root[[0, 1, -1]].round(4).tolist())
