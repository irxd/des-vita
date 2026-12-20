"""Collision meshes of a map: h*.hkx (detailed) and l*.hkx (simple), one Havok mesh shape per file."""
import struct
import numpy as np
from hkx import Hkx


def load_hit(data):
    """-> [(vertices (n,3), triangles (m,3), surface type)], in the part's own space"""
    h, out = Hkx(data), []
    subs = [o for o, c in h.objects if c == 'hkpStorageExtendedMeshShapeMeshSubpartStorage']
    params = [o for o, c in h.objects if c == 'CustomMeshParameter']
    if params and len(subs) != len(params):
        raise ValueError('%d meshes, %d surface records' % (len(subs), len(params)))
    for s, p in zip(subs, params or [None] * len(subs)):         # some files name no surfaces
        vo, vn = h.array(s + 8)
        io, ins = h.array(s + 20)
        if not vn or not ins:
            continue
        v = np.frombuffer(h.d, '>f4', vn * 4, vo).reshape(-1, 4)[:, :3].astype(np.float32)
        t = np.frombuffer(h.d, '>u2', ins, io).reshape(-1, 4)[:, :3].astype(np.int32)    # the 4th is padding
        if t.max() >= vn:
            raise ValueError('index out of range')
        out.append((v, t, h.u32(p + 0x20) if p is not None else 0))
    return out
