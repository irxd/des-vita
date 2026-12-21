"""Packs the converted files for the Vita, whose card is slow: LZ4 in blocks of 256 KB, read by engine/in.c
  port/venv/Scripts/python tools/demake/pack.py          port/demake/data -> port/demake/vita (git-ignored: the user's game data, never share it)
Copy what is in port/demake/vita to ux0:data/desvita_demo/. Only files that are newer than their packed ones are done again. Needs `pip install lz4`.
"""
import os, shutil, struct, sys
import lz4.block
from mapstats import REPO

BLOCK = 256 * 1024
PACKED = ('.dmap', '.dhit', '.step', '.dchr', '.snd', '.sfx', '.dui', '.nav', '.scn', '.mov', 'face.dat', 'loading.dat')


def pack(d):
    parts = []
    for i in range(0, len(d), BLOCK):
        b = d[i:i + BLOCK]
        z = lz4.block.compress(b, mode='high_compression', compression=12, store_size=False)
        parts.append(z if len(z) < len(b) else b)
    return struct.pack('<4s3I', b'DPAK', BLOCK, len(d), len(parts)) + b''.join(struct.pack('<I', len(p)) for p in parts) + b''.join(parts)


def main():
    a, b = (os.path.join(REPO, 'port', 'demake', x) for x in ('data', 'vita'))
    os.makedirs(b, exist_ok=True)
    before = after = 0
    for n in sorted(os.listdir(a)):
        x, y = os.path.join(a, n), os.path.join(b, n)
        if not os.path.isfile(x) or n.startswith('save'):     # the test build's saves: they must not take the place of the player's
            continue
        if not os.path.exists(y) or os.path.getmtime(y) < os.path.getmtime(x):
            if n.endswith(PACKED):
                with open(x, 'rb') as f:
                    d = pack(f.read())
                with open(y, 'wb') as f:
                    f.write(d)
            else:
                shutil.copyfile(x, y)
            print(n)
        before += os.path.getsize(x)
        after += os.path.getsize(y)
    print('%.1f MB -> %.1f MB in %s' % (before / 1048576, after / 1048576, b))


if __name__ == '__main__':
    sys.exit(main())
