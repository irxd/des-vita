"""Havok 5.5.0 packfile (.hkx) reader, big-endian 32-bit as on the PS3: sections, class names, objects and pointers.
  python tools/demake/hkx.py <file.hkx>      lists the objects
Layout worked out from the files' own headers: a 64-byte file header, 48-byte section headers, and in the data
section three fixup tables: local {from, to}, global {from, section, to}, virtual {object, section, class name}.
"""
import struct, sys


class Hkx:
    def __init__(self, data):
        if struct.unpack_from('>2I', data, 0) != (0x57E0E057, 0x10C0C010):
            raise ValueError('not a big-endian Havok packfile')
        self.version = data[0x28:0x37].split(b'\0')[0].decode()
        if data[0x10:0x12] != b'\x04\x00':
            raise ValueError('expected 4-byte pointers, big-endian')
        self.sections = {}
        order = []
        for i in range(struct.unpack_from('>i', data, 0x14)[0]):
            o = 0x40 + i * 48
            name = data[o:o + 19].split(b'\0')[0].decode()
            start, local, glob, virt, exports, _, end = struct.unpack_from('>7i', data, o + 20)
            self.sections[name] = (start, local, glob, virt, exports, end)
            order.append(name)
        cs = self.sections['__classnames__'][0]
        start, local, glob, virt, exports, _ = self.sections['__data__']
        self.d = data[start:start + local]
        self.ptr = {}
        for o in range(start + local, start + glob - 7, 8):
            a, b = struct.unpack_from('>2i', data, o)
            if a != -1:
                self.ptr[a] = b
        for o in range(start + glob, start + virt - 11, 12):
            a, s, b = struct.unpack_from('>3i', data, o)
            if a != -1:
                if order[s] == '__data__':         # some files also point to type descriptions
                    self.ptr[a] = b
        self.objects = []                      # (offset in data, class name)
        for o in range(start + virt, start + exports - 11, 12):    # tables are padded to 16
            a, s, b = struct.unpack_from('>3i', data, o)
            if a != -1:
                self.objects.append((a, data[cs + b:data.index(b'\0', cs + b)].decode()))
        self.cls = dict(self.objects)

    def u32(self, o): return struct.unpack_from('>I', self.d, o)[0]
    def i32(self, o): return struct.unpack_from('>i', self.d, o)[0]
    def f32(self, o, n): return struct.unpack_from('>%df' % n, self.d, o)
    def array(self, o):
        """hkArray at o -> (offset of its elements or None, count)"""
        return self.ptr.get(o), self.i32(o + 4)


if __name__ == '__main__':
    h = Hkx(open(sys.argv[1], 'rb').read())
    print(h.version, {k: v[0] for k, v in h.sections.items()}, len(h.d))
    ends = sorted([o for o, _ in h.objects] + [len(h.d)])
    for o, c in h.objects:
        n = ends[ends.index(o) + 1] - o
        print('%06x %7d %s' % (o, n, c))
        for w in range(0, min(n, 0xC0), 4):
            if w % 32 == 0:
                print('   %03x' % w, end='')
            print(' %s%08x' % ('*' if o + w in h.ptr else ' ', h.ptr.get(o + w, h.u32(o + w))), end='\n' if w % 32 == 28 else '')
        print()
