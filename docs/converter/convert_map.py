"""Converts a map's visible pieces into the engine's format (engine/map.h).
  port/venv/Scripts/python tools/demake/convert_map.py m08_00_00_00
Writes port/demake/data/<map>.dmap (git-ignored: it holds the user's game data, never share it).

Every placed piece is moved to world space, its strips become triangle lists, and large meshes are cut into
CELL-metre blocks so the engine can skip what the camera does not see. Textures keep their DXT data as it is.
"""
import glob, os, re, struct, sys
import numpy as np
import face, objects
from mapstats import GAME, REPO, read, sf
from msb import Msb
from params import load_bnd

CELL = 12.0
MAGIC, VERSION = b'DMAP', 7
BLOCK = 65535                               # vertices per vertex buffer: 16-bit indices reach all of it
TEST, BLEND, ADD, UNLIT, LIGHTMAP, WATER = 1, 2, 4, 8, 16, 32
VERTEX = np.dtype([('pos', '<f4', 3), ('uv', '<i2', 2), ('uvl', '<i2', 2), ('normal', 'i1', 4), ('color', 'u1', 4)])
DRAW = struct.Struct('<3f3f4I3i4I4B')         # box min, max; first index, index count, vertex block, flags;
                                            # texture, light map, part; 128 group bits; light, fog, scatter, 0


def rotation(deg):
    x, y, z = np.radians(deg)
    cx, sx, cy, sy, cz, sz = np.cos(x), np.sin(x), np.cos(y), np.sin(y), np.cos(z), np.sin(z)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return ry @ rz @ rx


def strip_to_list(idx):
    """Triangle strips (0xFFFF restarts) -> (n, 3), degenerate triangles dropped, winding kept."""
    idx = np.asarray(idx, np.int64)
    if len(idx) < 3:
        return np.zeros((0, 3), np.int64)
    t = np.stack([idx[:-2], idx[1:-1], idx[2:]], 1)
    cut = np.flatnonzero(idx == 0xFFFF)
    start = np.zeros(len(idx), np.int64)
    start[cut + 1 if len(cut) and cut[-1] + 1 < len(idx) else cut[:-1] + 1] = (cut if len(cut) and cut[-1] + 1 < len(idx) else cut[:-1]) + 1
    odd = (np.arange(len(t)) - np.maximum.accumulate(start)[:len(t)]) & 1
    t[odd == 1] = t[odd == 1][:, [1, 0, 2]]
    ok = (t != 0xFFFF).all(1) & (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    return t[ok]


def flags_of(mtd):
    f = 0
    if '_Edge' in mtd: f |= TEST
    if '_Alp' in mtd: f |= BLEND
    if '_Add' in mtd: f |= ADD
    if '[Dn]' in mtd: f |= UNLIT
    if '[We]' in mtd: f |= WATER | BLEND
    if 'L]' in mtd: f |= LIGHTMAP
    return f


def values(n):
    """What stands before n numbers of a material file. The three bytes after the CA can be anything"""
    return re.compile(b'\xca...' + re.escape(struct.pack('<I', n)), re.S)


def mtd_float(d, name, n):
    """A material parameter's values: after its name and type name, 37 bytes or so of block headers, then the count and the floats."""
    i = d.find(struct.pack('<I', len(name)) + name.encode() + b'\xa3')
    j = values(n).search(d, i, i + 160) if i >= 0 else None
    return np.array(struct.unpack_from('<%df' % n, d, j.end())) if j else np.ones(n)         # some kinds, such as water, have none


def ambient(tex):
    """The colours in the middle of the six faces (+x -x +y -y +z -z) of a blurred surrounding-light cube map, A8R8G8B8."""
    w, f = tex['w'], np.frombuffer(tex['data'], np.uint8).reshape(6, tex['w'], tex['w'], 4)
    return f[:, w // 2 - 2:w // 2 + 2, w // 2 - 2:w // 2 + 2, 1:].mean((1, 2)) / 255


def mtd_int(d, name):
    """The same for a whole number: after its C5"""
    i = d.index(struct.pack('<I', len(name)) + name.encode() + b'\xa3')
    return struct.unpack_from('<i', d, re.compile(rb'\xc5...\1\0\0\0'.replace(rb'\1', b'\x01'), re.S).search(d, i, i + 160).end())[0]


def parameters(d):
    """All number parameters of a material file, by name"""
    out, names = {}, [(m.group().decode(), m.end()) for m in re.finditer(rb'g_[A-Za-z_0-9]+', d)]
    for i, (n, at) in enumerate(names):
        s = d[at:names[i + 1][1] if i + 1 < len(names) else len(d)][:200]
        for c in (1, 2, 3, 4):
            j = values(c).search(s)
            if j and j.end() <= len(s) - 4 * c:
                out.setdefault(n, struct.unpack_from('<%df' % c, s, j.end()))
                break
    return out


# what engine/map.c's water shader has built in
WAVES = {'g_TexScroll_0': (-0.1, 0), 'g_TileScale_0': (0.03, 0.07), 'g_TileScale_1': (0.2, 0.1), 'g_TileScale_2': (1, 0.07), 'g_TileBlend_0': (1,),
         'g_TileBlend_1': (0.8,), 'g_TileBlend_2': (0.5,), 'g_WaterFadeBegin': (0.5,), 'g_SpecularPower': (100,), 'g_BumpMapSmoose': (1,)}


def water(v, mtd):
    """Water lies flat and has one set of texture places: the free fields hold its colour with strength (normal) and how much it reflects, seen from
    above and in all (uvl)"""
    p = parameters(mtd)
    for k, want in WAVES.items():
        if not np.allclose(p[k], want, atol=1e-5):
            print('water with other', k, p[k])
    v['normal'] = np.round(np.array(p['g_WaterColor']) * 127)
    v['uvl'] = np.round(np.array([p['g_FresnelBias'][0], p['g_FresnelScale'][0]]) * 1024)


def all_round(t, side=64):
    """A blurred surroundings cube (A8R8G8B8) -> one round picture of all directions: (x, y, z) is at (x, z) / sqrt(2 + 2 y)"""
    w, cube = t['w'], np.frombuffer(t['data'], np.uint8).reshape(6, t['w'], t['w'], 4)[..., 1:].astype(float)
    k = (np.arange(side * 2) + 0.5) / side - 1                              # twice as fine, halved below
    x, z = np.meshgrid(k, k)
    r = np.maximum(np.hypot(x, z), 1)
    x, z = x / r, z / r
    q = np.minimum(x * x + z * z, 1)
    px = cube_look(cube, 2 * x * np.sqrt(1 - q), 1 - 2 * q, 2 * z * np.sqrt(1 - q))
    return face.texture(t['name'] + '_round', px.reshape(side, 2, side, 2, 3).mean((1, 3)))


def cube_look(cube, x, y, z):
    w = cube.shape[1]
    ax, ay, az = abs(x), abs(y), abs(z)
    f = np.where((ax >= ay) & (ax >= az), np.where(x > 0, 0, 1), np.where(ay >= az, np.where(y > 0, 2, 3), np.where(z > 0, 4, 5)))
    m = np.maximum(np.maximum(ax, ay), az)
    u, v = np.choose(f, [-z, z, x, x, x, -x]) / m, np.choose(f, [-y, -y, z, -z, -y, -y]) / m
    return cube[f, np.clip(((v + 1) / 2 * w).astype(int), 0, w - 1), np.clip(((u + 1) / 2 * w).astype(int), 0, w - 1)]


def sky_disc(t, side=128):
    """A surroundings cube (DXT1) -> its upper half as one round picture: direction (x, y, z) is at (x, z) / (1 + y)"""
    w, n = t['w'], len(t['data'])
    chain = sum(max((w >> i) + 3 >> 2, 1) ** 2 * 8 for i in range(int(np.log2(w)) + 1))
    step = chain + 127 & ~127
    assert step * 5 + chain == n and sf.TPF_BC[t['format']] == 1, (t['name'], n)
    cube = np.stack([face.pixels(dict(t, data=t['data'][step * i:step * i + chain])) for i in range(6)]).astype(float)
    k = (np.arange(side * 2) + 0.5) / side - 1                              # twice as fine, halved below
    x, z = np.meshgrid(k, k)
    r = np.maximum(np.hypot(x, z), 1)
    x, z = x / r, z / r
    y = 1 - x * x - z * z
    x, z = 2 * x, 2 * z
    px = cube_look(cube, x, y, z)
    return face.texture(t['name'] + '_disc', px.reshape(side, 2, side, 2, 4).mean((1, 3)))


def bone_world(fl):
    """Each bone's place in the model"""
    out = []
    for b in fl.bones:
        t, r = struct.unpack_from('>3f', b['raw'], 0), struct.unpack_from('>3f', b['raw'], 16)
        s, parent = struct.unpack_from('>3f', b['raw'], 32), struct.unpack_from('>h', b['raw'], 28)[0]
        m = np.eye(4)
        m[:3, :3], m[:3, 3] = rotation(np.degrees(r)) * np.array(s), t
        out.append(out[parent] @ m if parent >= 0 else m)
    return out


def facing(part):
    """degrees a creature looks to, 0 = +z: the files turn a model that looks to -z (measured on the PC build)"""
    return (part['rot'][1] + 360) % 360 - 180


def mesh_vertices(fl, me, rot, pos, scale, pose=None):
    """Vertices in the world. Map pieces are not skinned, but each vertex names the bone that places it: gates, parts of walls.
    pose: a matrix per bone for skinned models"""
    m = fl.materials[me['material']]
    buf = me['vbufs']['buffers'][0]
    lay = m['layouts'][buf['layout']]
    raw = np.frombuffer(buf['data'], np.uint8).reshape(-1, lay['size'])[:me['vertex_count']]
    col = lambda off, t, n: raw[:, off:off + np.dtype(t).itemsize * n].copy().view(t)
    out = np.zeros(len(raw), VERTEX)
    out['color'] = 255
    uvs, places = [], np.tile(np.eye(4), (len(raw), 1, 1))
    for _, off, typ, sem, _ in lay['members']:
        if sem == 2:
            at = np.array([b if 0 <= b < len(fl.bones) else -1 for b in me['bone_indices']] + [-1] * 256)[raw[:, off:off + 4]]
            places = np.stack((pose or bone_world(fl)) + [np.eye(4)])[at]
    weight = next((col(off, '>i2', 4) / 32767 for _, off, _, sem, _ in lay['members'] if sem == 1), None)
    if places.ndim == 4:                                 # four bones: mixed if there are weights, else the first
        if weight is None or pose is None:
            places = places[:, 0]
        else:
            weight = np.maximum(weight, 0) / np.maximum(np.maximum(weight, 0).sum(1, keepdims=True), 1e-6)
            places = np.einsum('nb,nbij->nij', weight, places)
    for _, off, typ, sem, _ in lay['members']:
        if sem == sf.SEM_POSITION:
            p = np.einsum('nij,nj->ni', places[:, :3, :3], col(off, '>f4', 3).astype(float)) + places[:, :3, 3]
            out['pos'] = (p * scale) @ rot.T + pos
        elif sem == sf.SEM_NORMAL:
            n = np.einsum('nij,nj->ni', places[:, :3, :3], (raw[:, off:off + 3].astype(float) - 127) / 127) @ rot.T
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)
            out['normal'][:, :3] = np.round(n * 127)
        elif sem == sf.SEM_COLOR:
            out['color'] = raw[:, off:off + 4]
        elif sem == sf.SEM_UV:
            u = col(off, '>i2', 4 if typ == 0x16 else 2).astype('<i2')
            uvs += [u[:, i:i + 2] for i in range(0, u.shape[1], 2)]
    if uvs:
        out['uv'], out['uvl'] = uvs[0], uvs[-1]
    return out


def torches(msb, points):
    """The section's lights (events of type 0, one at every torch): -> colour, end, 1 / fade, places (x, y, z, how many there).
    Two pieces of map name the same one in m08_00: it counts twice in the original (seen in its shader's numbers)."""
    at, rows = {}, set()
    for e in msb.sections['EVENT_PARAM_ST']:
        if msb._i(e + 8) == 0:
            point, row = msb._i(e + msb._i(e + 16) + 4), msb._i(e + msb._i(e + 20) + 4)
            if row >= 0:
                rows.add(row)
                k = tuple(np.round(msb.points[point]['pos'], 3))
                at[k] = at.get(k, 0) + 1
    if not at:
        return np.zeros(3), 1, 1, []
    r, = [points[i] for i in rows]                              # one row in all of a section (so in m08)
    col = [r['col' + c] / 255 * r['colA'] / 100 for c in 'RGB']
    return np.array(col), r['dwindleEnd'], 1 / max(r['dwindleEnd'] - r['dwindleBegin'], 1e-3), [(*k, n) for k, n in at.items()]


def torch_light(v, end, fade, at):
    """how much of the torches' light falls on each vertex"""
    out = np.zeros(len(v))
    for *p, n in at:
        to = np.array(p) - v['pos']
        d = np.maximum(np.linalg.norm(to, axis=1), 1e-3)
        out += n * np.clip((end - d) * fade, 0, 1) * np.maximum((v['normal'][:, :3] / 127 * to).sum(1) / d, 0)
    return out


def main(name):
    msb = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', name + '.msb')))
    area, folder = os.path.join(GAME, 'MAP', name[:3].upper()), os.path.join(GAME, 'MAP', name.upper())
    tpf = {}
    for f in sorted(glob.glob(os.path.join(area, '*.tpf')) + glob.glob(os.path.join(folder, '*.tpf'))):
        for t in sf.Tpf(read(f)).textures:
            tpf[t['name'].lower()] = t
    mtds = {e['name'].split('\\')[-1].lower(): e['data'] for e in sf.Bnd3(read(os.path.join(GAME, 'MTD', 'mtd.mtdbnd'))).entries}
    tex_ids, tex_list = {}, []

    def texture(m, kind, tpf=tpf, own=''):
        for t in m['textures']:
            if t['type'] == kind:
                n = t['path'].split('\\')[-1].lower().rsplit('.', 1)[0]
                if n not in tpf:
                    return -1
                if own + n not in tex_ids:
                    tex_ids[own + n] = len(tex_list)
                    tex_list.append(tpf[n])
                return tex_ids[own + n]
        return -1

    verts, idxs, draws, nv, ni, skipped = [], [], [], 0, 0, []
    use = [p['offset'] for p in msb.in_use()]
    pieces = [(p, sf.Flver0(read(os.path.join(folder, p['model'] + '.flver'))), tpf, 0, None) for p in msb.parts
              if p['type'] == 'mappiece' and p['offset'] in use]
    kinds, things = {}, objects.placed(msb)
    for p, number, _, anim in things:
        ob = kinds[p['model']] = kinds.get(p['model']) or objects.Object(p['model'])
        if p['model'] in objects.SHINY:
            continue                                            # drawn by engine/game.c with the characters' light
        skinned = any(x[3] == 1 for m in ob.flver.materials for l in m['layouts'] for x in l['members'])
        pieces.append((p, ob.flver, ob.textures, number, ob.pose(max(anim, 1), bone_world(ob.flver)) if skinned else None))
    fire = torches(msb, load_bnd('DRAWPARAM/a%s_drawparam.parambnd' % name[1:3])['%s_PointLightBank' % name[:3]][1])
    for pi, (p, fl, own, number, pose) in enumerate(pieces):
        rot, o = rotation(p['rot']), p['offset']
        groups = struct.unpack_from('>4I', msb.d, o + 0x38)
        ent = o + struct.unpack_from('>i', msb.d, o + 0x58)[0]
        light, fog, scatter = msb.d[ent + 4], msb.d[ent + 5], msb.d[ent + 6]
        for me in fl.meshes:
            m = fl.materials[me['material']]
            v = mesh_vertices(fl, me, rot, np.array(p['pos']), np.array(p['scale']), pose)
            mtd = mtds[m['mtd'].split('\\')[-1].lower()]
            power = mtd_float(mtd, 'g_DiffuseMapColor', 3) * mtd_float(mtd, 'g_DiffuseMapColorPower', 1)
            if power.max() > 1:
                print('bright material cut to 1:', m['mtd'].split('\\')[-1], power)
            v['color'][:, :3] = np.round(np.minimum(v['color'][:, :3] * power, 255))
            tri = strip_to_list(me['indices'])
            if not len(tri):
                continue
            flags, diffuse = flags_of(m['mtd'].split('\\')[-1]), texture(m, 'g_Diffuse', own, p['model'] if own is not tpf else '')
            lmap = texture(m, 'g_Lightmap') if flags & LIGHTMAP else -1
            if flags & WATER:
                water(v, mtd)
                env = next(t['path'] for t in m['textures'] if t['type'] == 'g_Envmap').split('\\')[-1].lower().rsplit('.', 1)[0]
                tpf[env + '_disc'] = tpf.get(env + '_disc') or sky_disc(tpf[env])
                diffuse, lmap = texture({'textures': [{'type': 'g_Envmap', 'path': env + '_disc'}]}, 'g_Envmap'), texture(m, 'g_Bumpmap')
            if diffuse < 0:
                skipped.append((p['name'], m['mtd'].split('\\')[-1]))
                continue
            if lmap < 0 and not flags & WATER:
                v['uvl'] = 0
                if own is not tpf:                              # objects; pieces of the map get none in the original either
                    v['uvl'][:, 0] = np.round(torch_light(v, *fire[1:]) * 1024)
            mid = v['pos'][tri].mean(1)[:, [0, 2]]
            side = max(CELL, np.ptp(mid, axis=0).max() / 6)         # far scenery is huge: no more than about 6 x 6 blocks
            cell = np.floor(mid / side).astype(np.int64) if len(tri) > 600 else np.zeros((len(tri), 2), np.int64)
            for c in np.unique(cell, axis=0):
                t = tri[(cell == c).all(1)]
                used, inv = np.unique(t, return_inverse=True)
                vv = v[used]
                lo, hi = vv['pos'].min(0), vv['pos'].max(0)
                state = (2 if flags & (BLEND | ADD) else flags & TEST, -1 if flags & WATER else diffuse, lmap)   # opaque, cut-out, blended
                draws.append((state, (*lo, *hi), (flags, diffuse, lmap, pi, *groups, light, fog, scatter, number), vv, inv.reshape(-1)))
    draws.sort(key=lambda d: d[0])              # the engine draws in file order
    packed, blocks = [], [[0, 0]]               # blocks: first vertex, count
    for _, box, rest, vv, idx in draws:
        if blocks[-1][1] + len(vv) > BLOCK:
            blocks.append([nv, 0])
        packed.append(DRAW.pack(*box, ni, len(idx), len(blocks) - 1, *rest))
        verts.append(vv)
        idxs.append((idx + blocks[-1][1]).astype('<u2'))
        blocks[-1][1] += len(vv)
        nv += len(vv)
        ni += len(idx)
    tables = load_bnd('DRAWPARAM/a%s_drawparam.parambnd' % name[1:3])
    airs = tables['s%s_LightBank' % name[1:3]][1]             # for effects: the same rows, some with another first light (read off the PC build's splash)
    lights, fogs, scats, points = (tables['%s_%s' % (name[:3], t)][1] for t in ('LightBank', 'FogBank', 'LightScatteringBank', 'PointLightBank'))

    def rgb(r, pre, post=''):
        return [r[pre + c + post] / 255 * r[pre + 'A' + post] / 100 for c in 'RGB']
    L, F, S, P = bytearray(), bytearray(), bytearray(), bytearray()
    for i in range(64):
        r, air = lights[i], [rgb(airs[i], 'col', k) for k in ('_0', '_u', '_d')]
        for k in '012':
            x, y = np.radians(r['degRotX_' + k]), np.radians(r['degRotY_' + k])
            L += struct.pack('<4f', np.cos(x) * np.sin(y), -np.sin(x), np.cos(x) * np.cos(y), 0)   # travel direction
            L += struct.pack('<4f', *rgb(r, 'col', '_' + k), air[0][int(k)])
        for k in ('_u', '_d', '_du', '_dd'):
            L += struct.pack('<4f', *rgb(r, 'col', k), 0)
        env = tpf.get('envdif_%s_%03d' % (name[:3], r['envDif']))
        for k, c in enumerate(ambient(env) if env else np.zeros((6, 3))):
            L += struct.pack('<4f', *(c * rgb(r, 'envDif_col')), (air[1] + air[2])[k])
        r = fogs[i]
        F += struct.pack('<8f', r['fogBeginZ'], r['fogEndZ'], r['degRotZ'] / 100, r['degRotW'] / 100, *rgb(r, 'col'), 0)
        r = scats[i]
        x, y = np.radians(r['sunRotX']), np.radians(r['sunRotY'])
        S += struct.pack('<16f', np.cos(x) * np.sin(y), -np.sin(x), np.cos(x) * np.cos(y), r['distanceMul'] / 100,
                         *rgb(r, 'sun'), r[' inscatteringMul'] / 100, *rgb(r, 'reflectance'), r['blendCoef'] / 100,
                         r['lsHGg'], r['lsBetaRay'], r['lsBetaMie'], 0)
        r = points[i]
        P += struct.pack('<8f', *rgb(r, 'col'), r['dwindleEnd'], 1 / max(r['dwindleEnd'] - r['dwindleBegin'], 1e-3), 0, 0, 0)
    assert len(fire[3]) <= 32
    P += struct.pack('<5fI2I', *fire[0], fire[1], fire[2], len(fire[3]), 0, 0) + struct.pack('<128f', *np.ravel(fire[3]), *[0] * (128 - 4 * len(fire[3])))
    start = next(p for p in msb.parts if p['type'] == 'player')
    tex_head, blob = bytearray(), bytearray()
    for t in tex_list:
        tex_head += struct.pack('<2H2B2x2I', t['w'], t['h'], sf.TPF_BC.get(t['format'], 0), t['mips'] or 16,   # 0 = the full chain
                                len(blob), len(t['data']))
        blob += t['data'] + b'\0' * (-len(t['data']) % 16)
    vb, ib = np.concatenate(verts).tobytes(), np.concatenate(idxs).tobytes()
    ib += b'\0' * (-len(ib) % 4)
    head = MAGIC + struct.pack('<7I4f', VERSION, len(tex_list), len(draws), nv, ni, len(blob), len(blocks), *start['pos'],
                               np.radians(facing(start)))
    floor = next(p for p in msb.in_use() if p['type'] == 'collision')       # one row in all of a section (counted in m08)
    r = tables[name[:3] + '_ShadowBank'][1][msb.d[floor['offset'] + msb._i(floor['offset'] + 0x58) + 8]]
    x, y = np.radians(r['lightDegRotX']), np.radians(r['lightDegRotY'])
    head += struct.pack('<6f', np.cos(x) * np.sin(y), -np.sin(x), np.cos(x) * np.cos(y), r['densityRatio'] / 100,
                        r['fadeBeginDist'] + r['fadeDist'], 1 / max(r['fadeDist'], 1e-3))
    out = os.path.join(REPO, 'port', 'demake', 'data', name + '.dmap')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'wb') as f:
        for part in (head, L, F, S, P, tex_head, b''.join(packed),
                     b''.join(struct.pack('<2I', *b) for b in blocks), vb, ib, blob):
            f.write(part)
    print('%s: %d draws, %d vertices, %d triangles, %d textures, %.1f MB' %
          (out, len(draws), nv, ni // 3, len(tex_list), os.path.getsize(out) / 1048576))
    with open(os.path.join(REPO, 'port', 'demake', 'data', name + '.obj'), 'w', newline='\n') as f:      # what can break, in order
        for p, number, strength, _ in things:
            if strength:
                lo, hi = objects.bounds(kinds[p['model']].flver)
                f.write('%s %.3f %.3f %.3f %.1f %.3f %.3f %g\n' % (p['model'], *p['pos'], p['rot'][1], max(hi[0] - lo[0], hi[2] - lo[2]) / 2, hi[1] - lo[1], strength[0]))
        for p, number, _, _ in things:
            if p['model'] in objects.SHINY:
                ent = p['offset'] + msb._i(p['offset'] + 0x58)
                f.write('+ %s %d %d %d %d' % (p['model'], number, *msb.d[ent + 4:ent + 7]) + ' %.4f' * 12 % (*p['pos'], *rotation(p['rot']).reshape(-1)) + '\n')
    print('%d objects, %d can break; skipped (no texture): %s' % (len(things), sum(1 for t in things if t[2]), skipped))


if __name__ == '__main__':
    main(sys.argv[1])
