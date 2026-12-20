"""The game's screen layouts (MENU/menu.drb): dialogs made of named pieces, each a picture cut from a texture, a text, a frame...
  port/venv/Scripts/python tools/demake/drb.py [part of a dialog's name]      lists dialogs and their pieces"""
import os, struct, sys
from mapstats import GAME, read


class Drb:
    def __init__(self, name='menu'):
        d, o, self.part = read(os.path.join(GAME, 'MENU', name + '.drb')), 0, {}
        while o < len(d):
            size = struct.unpack_from('>I', d, o + 4)[0]
            self.part[bytes(c for c in d[o:o + 4][::-1] if c).decode()] = d[o + 16:o + 16 + size]
            o += 16 + size
        u = lambda p, f, at: struct.unpack_from('>' + f, self.part[p], at)
        self.textures = [self.text(u('TEXI', 'I', 16 * i)[0]) for i in range(len(self.part['TEXI']) // 16)]
        self.dialogs = {}
        n = len(self.part['DLGO']) // 32
        objects = [(self.text(a), *self.shape(b), self.control(c)) for a, b, c in (u('DLGO', '3i', 32 * i) for i in range(n))]
        for i in range(0, len(self.part['DLG']), 64):
            w = u('DLG', '10i', i)
            self.dialogs[self.text(w[0])] = objects[w[9] // 32:w[9] // 32 + w[8]]

    def text(self, o):
        d = self.part['STR']
        e = o
        while d[e:e + 2] != b'\0\0':
            e += 2
        return d[o:e].decode('utf-16-be')

    def shape(self, o):
        """-> (kind, (left, top, right, bottom), the bytes after that)"""
        kind, at = struct.unpack_from('>2I', self.part['SHAP'], o)
        p = self.part['SHPR']
        kind, box = self.text(kind), struct.unpack_from('>4h', p, at)
        more = None
        if kind == 'Sprite':                                 # cut from the texture: left, top, right, bottom; mirrored; colour
            cut, (tex, flags, rgba) = struct.unpack_from('>4h', p, at + 8), struct.unpack_from('>hHI', p, at + 16)
            more = (self.textures[tex] if 0 <= tex < len(self.textures) else tex, cut, flags, '%08x' % rgba, p[at + 24:at + 44].hex(' ', 4))
        elif kind != 'Null':
            more = p[at + 8:at + 48].hex(' ', 2)
        return kind, box, more

    def control(self, o):
        kind, at = struct.unpack_from('>2I', self.part['CTRL'], o)
        return self.text(kind), self.part['CTPR'][at:at + 16].hex(' ', 4)


if __name__ == '__main__':
    b = Drb()
    print(list(enumerate(b.textures)))
    for n, g in b.dialogs.items():
        if len(sys.argv) < 2:
            print(n, len(g))
        elif n.startswith(sys.argv[1]):
            print('==', n)
            for o in g:
                print('  ', *o)
