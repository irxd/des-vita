"""What a map weighs: placed parts, triangles, materials, textures.
  port/venv/Scripts/python tools/demake/mapstats.py m08_00_00_00
Prints numbers only; reads the user's own game files under port/.
"""
import collections, glob, os, sys
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, 'port', 'des-recomp', 'tools'))   # timboat/demons-souls-recomp, MIT
import souls_formats as sf
from msb import Msb

GAME = os.path.join(REPO, 'port', 'des-recomp', 'game', 'PS3_GAME', 'USRDIR')


def read(path):
    raw = open(path, 'rb').read()
    return sf.dcx_decompress(raw)[0] if raw[:4] in (b'DCX\0', b'DCP\0') else raw


def triangles(me):
    return sum(1 for a, b, c in sf.strip_triangles(me['indices']) if a != b and b != c and a != c)


def main(name):
    msb = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', name + '.msb')))
    print('parts:', dict(collections.Counter(p['type'] for p in msb.parts)))
    for t in ('enemy', 'object', 'player', 'dummyenemy'):
        print(t + ':', dict(collections.Counter(p['model'] for p in msb.parts if p['type'] == t)))
    folder = os.path.join(GAME, 'MAP', name.upper())
    total = draws = verts = 0
    mtds, texs, layouts = collections.Counter(), collections.Counter(), collections.Counter()
    rows = []
    for p in msb.parts:
        if p['type'] != 'mappiece':
            continue
        fl = sf.Flver0(read(os.path.join(folder, p['model'] + '.flver')))
        n = 0
        for me in fl.meshes:
            m = fl.materials[me['material']]
            t = triangles(me)
            n += t
            verts += me['vertex_count']
            mtds[m['mtd'].split('\\')[-1]] += t
            for x in m['textures']:
                texs[(x['type'], x['path'].split('\\')[-1].lower().rsplit('.', 1)[0])] += 1
            lay = m['layouts'][me['vbufs']['buffers'][0]['layout']]
            layouts[tuple((hex(s[2]), s[3]) for s in lay['members'])] += 1
        draws += len(fl.meshes)
        total += n
        rows.append((n, len(fl.meshes), p['name'], tuple(round(x, 1) for x in p['pos'])))
    print('map pieces: %d, meshes %d, triangles %d, vertices %d' % (len(rows), draws, total, verts))
    for r in sorted(rows, reverse=True):
        print('  %7d tris %3d meshes %s %s' % r)
    print('materials by triangles:')
    for k, v in mtds.most_common():
        print('  %7d %s' % (v, k))
    print('vertex layouts:', *layouts.items(), sep='\n  ')
    tpf = {}
    area = os.path.join(GAME, 'MAP', name[:3].upper())
    for f in glob.glob(os.path.join(area, '*.tpf')) + glob.glob(os.path.join(folder, '*.tpf')):
        for t in sf.Tpf(read(f)).textures:
            tpf[t['name'].lower()] = t
    by = collections.defaultdict(lambda: [0, 0])
    missing, seen = [], set()
    for typ, n in texs:
        if n in seen:
            continue
        seen.add(n)
        if n in tpf:
            by[(typ, tpf[n]['format'], tpf[n]['w'], tpf[n]['h'])][0] += 1
            by[(typ, tpf[n]['format'], tpf[n]['w'], tpf[n]['h'])][1] += len(tpf[n]['data'])
        elif n:
            missing.append((typ, n))
    print('textures used: %d, %.1f MB' % (sum(v[0] for v in by.values()), sum(v[1] for v in by.values()) / 1048576))
    for k, v in sorted(by.items(), key=lambda kv: -kv[1][1]):
        print('  %s: %d, %.1f MB' % (k, v[0], v[1] / 1048576))
    print('missing:', missing[:20], len(missing))


if __name__ == '__main__':
    main(sys.argv[1])
