"""What an enemy's body does once it is dead: the rigid bodies, joints and limits of its ragdoll, for engine/ragdoll.c
  PYTHONPATH=tools/demake port/venv/Scripts/python tools/demake/convert_rag.py          -> port/demake/data/<character>.rag (git-ignored)
They are in CHR/<c>/<c>.chrbnd, <c>.hkx (Havok 5.5.0). Layouts worked out from the files, checked against the PC build: docs/NOTES.md.
"""
import os, struct, sys
import numpy as np
from mapstats import GAME, REPO, read, sf
from hkx import Hkx
from convert_chr import Skeleton, entries

WHO = {'c2000': 'c2000', 'c2010': 'c2010', 'c2010b': 'c2010', 'c2020': 'c2020'}        # the Vanguard has one too, but stays as its animation has it
# The game makes the bodies turn harder than the file says: their inverse inertia on the PC build, by the bone's name
MEASURED = {'c2000': {'Pelvis': (.0057879,) * 3, 'Thigh': (.014989, .0086818, .0086818), 'Calf': (.12199, .017088, .017088), 'Foot': (.12199, .12199, .25802),
                      'Spine': (.0081569,) * 3, 'Head': (.033819,) * 3, 'UpperArm': (.027473,) * 3, 'Forearm': (.26881, .027473, .027473)},
            'c2010': {'Pelvis': (.00596,) * 3, 'Thigh': (.01167, .00894, .00894), 'Calf': (.07331, .01388, .01388), 'Foot': (.07331, .07331, .1858),
                      'Spine': (.00776,) * 3, 'Head': (.03874,) * 3, 'UpperArm': (.0434, .0275, .0275), 'Forearm': (.3388, .0434, .0434)},
            'c2020': {'Pelvis': (.1015,) * 3, 'Thigh': (.1315,) * 3, 'Calf': (1.456, .1445, .1445), 'Foot': (1.456, 1.456, 2.525), 'Spine': (.1768, .1523, .1523),
                      'Neck': (.7238,) * 3, 'Head': (.9502, .7238, .7238), 'UpperArm': (.4679,) * 3, 'Forearm': (2.403, .581, .581), 'Hand': (3.81, 2.403, 2.403)}}


def rows(f):
    """hkTransform, columns of 4 -> 3x4"""
    return np.array(f).reshape(4, 4).T[:3]


def mat(f):
    """position, quaternion, scale (4 each) -> 4x4"""
    x, y, z, w = f[4:8]
    m = np.eye(4)
    m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                 [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    m[:3, 3] = f[:3]
    return m


def shape(h, s):
    """-> two points, radius"""
    if h.cls[s] != 'hkpCapsuleShape':
        raise ValueError('not a capsule: ' + h.cls[s])
    return h.f32(s + 0x20, 3), h.f32(s + 0x30, 3), h.f32(s + 0x10, 1)[0]


def convert(name, c):
    es = entries(c, c + '.chrbnd')
    h = Hkx(es[c + '.hkx'])
    names = Skeleton(entries(c, c + '.anibnd')['skeleton.hkx']).names

    def text(o):
        a = h.ptr[o]
        return h.d[a:h.d.index(b'\0', a)].decode('latin1')

    doll = next(o for o, n in h.objects if n == 'hkaRagdollInstance')
    at, n = h.array(doll + 8)
    bodies = [h.ptr[at + 4 * i] for i in range(n)]
    at, k = h.array(doll + 0x20)
    body_of = struct.unpack_from('>%di' % k, h.d, at)
    out = bytearray()
    for o in bodies:
        a, b, r = shape(h, h.ptr[o + 0x10])
        _, linear, angular = h.f32(o + 0x180, 3)
        im = h.f32(o + 0x19C, 1)[0]
        turn = next(v for q, v in MEASURED[c].items() if q in text(o + 0x70))
        out += struct.pack('<16f', *a, *b, r, *h.f32(o + 0x160, 3), *turn, im, linear, angular)
    at, nj = h.array(doll + 0x14)
    for i in range(nj):
        o = h.ptr[at + 4 * i]
        d = h.ptr[o + 0xC]
        hinge = {'hkpRagdollConstraintData': 0, 'hkpLimitedHingeConstraintData': 1}[h.cls[d]]
        limits = (*h.f32(d + 0xC4, 2), 0, 0, 0) if hinge else (*h.f32(d + 0x104, 2), h.f32(d + 0x11C, 1)[0], *h.f32(d + 0x12C, 2))
        out += struct.pack('<3i29f', bodies.index(h.ptr[o + 0x14]), bodies.index(h.ptr[o + 0x18]), hinge,
                           *rows(h.f32(d + 0x20, 16)).reshape(-1), *rows(h.f32(d + 0x60, 16)).reshape(-1), *limits)
    driven = {}
    for m in [o for o, q in h.objects if q == 'hkaSkeletonMapper']:
        if h.ptr[m + 8] != h.ptr[doll + 0x2C]:
            continue                                         # the other way round
        to, _ = h.array(h.ptr[m + 12] + 0xC)
        at, q = h.array(m + 0x10)
        for i in range(q):
            a, b = struct.unpack_from('>2h', h.d, at + 64 * i)
            driven[names.index(text(h.ptr[to + 4 * b]))] = (body_of[a], mat(h.f32(at + 64 * i + 16, 12)))
    for bone, (body, m) in sorted(driven.items()):
        out += struct.pack('<2i12f', body, bone, *m[:3].reshape(-1))
    with open(os.path.join(REPO, 'port', 'demake', 'data', name + '.rag'), 'wb') as f:
        f.write(struct.pack('<4s4I', b'DRAG', 1, n, nj, len(driven)) + out)
    print('%s: %d bodies, %d joints, %d of %d bones follow them' % (name, n, nj, len(driven), len(names)), {body for body, _ in driven.values()} ^ set(range(n)))


if __name__ == '__main__':
    for name, c in WHO.items():
        if not sys.argv[1:] or name in sys.argv[1:]:
            convert(name, c)
