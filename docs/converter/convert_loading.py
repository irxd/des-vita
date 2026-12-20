"""The loading pictures: the original's 17 paintings (MENU/00.tpf to 16.tpf, layouts MENU/nowloading00.drb to 16) and the two lights over them.
  port/venv/Scripts/python tools/demake/convert_loading.py
Writes port/demake/data/loading.dat for engine/loading.c (git-ignored: it holds the user's game data, never share it).

Read off the PC build's screen (2026-12-18, three loadings, pictures 3, 4 and another): the painting stands as it is, its right 256 columns are
stored on their side below it; each light plays the 100 pictures of soul_sequence, 30 a second, added to what is below; the second is
49 pictures ahead of the first. Which painting comes is chosen at random.
"""
import io, os, struct
import numpy as np
from PIL import Image
from drb import Drb
from mapstats import GAME, REPO, read, sf

W, H, SIDE, FRAMES = 960, 544, 48, 100


def picture(t):
    """the texture as RGBA, through a DDS header for Pillow"""
    bc = sf.TPF_BC[t['format']]
    w, h = t['w'], t['h']
    n = ((w + 3) // 4) * ((h + 3) // 4) * (8 if bc == 1 else 16)
    head = b'DDS ' + struct.pack('<7I44x', 124, 0x1007, h, w, n, 0, 1) + struct.pack('<2I4s5I', 32, 4, {1: b'DXT1', 3: b'DXT5'}[bc], 0, 0, 0, 0, 0)
    head += struct.pack('<5I', 0x1000, 0, 0, 0, 0)
    return np.asarray(Image.open(io.BytesIO(head + t['data'][:n])).convert('RGBA'))


def main():
    sheet = None
    places, paintings = [], []
    for n in range(17):
        tex = sf.Tpf(read(os.path.join(GAME, 'MENU', '%02d.tpf' % n))).textures[0]
        if sheet is None:
            sheet = picture(sf.Tpf(read(os.path.join(GAME, 'MENU', 'nowloading%02d.tpf' % n))).textures[0])
        p = {q[0]: q for q in Drb('nowloading%02d' % n).dialogs['R07_%02d' % n]}
        a = picture(tex)[..., :3]
        whole = np.concatenate([a[:720, :1024], np.rot90(a[725:981, :720], 1)], 1)       # 1280 x 720
        paintings.append(np.asarray(Image.fromarray(whole).resize((W, H), Image.LANCZOS)).tobytes())
        light = []
        for name in ('icon_soul1', 'icon_soul2'):
            box, cut = p[name][2], p[name][3][1]
            light += [round(box[0] * W / 1280), round(box[1] * H / 720), cut[1] // 64 * 16 + cut[0] // 64]
        places.append(light)
    frames = bytearray()
    for k in range(FRAMES):
        cell = sheet[k // 16 * 64:k // 16 * 64 + 64, k % 16 * 64:k % 16 * 64 + 64, :3]
        frames += np.asarray(Image.fromarray(cell).resize((SIDE, SIDE), Image.LANCZOS)).tobytes()
    out = os.path.join(REPO, 'port', 'demake', 'data', 'loading.dat')
    with open(out, 'wb') as f:
        f.write(struct.pack('<4s6I', b'DLOD', 1, len(paintings), W, H, SIDE, FRAMES))
        for light in places:
            f.write(struct.pack('<6i', *light))
        f.write(frames)
        for s in paintings:
            f.write(s)
    print('%s: %d paintings, lights at %s, %.1f MB' % (out, len(paintings), places[:2], os.path.getsize(out) / 1048576))


if __name__ == '__main__':
    main()
