"""Demon's Souls MSB (map layout) reader: which models a map uses and where they stand.

Big-endian. A chain of sections, each {u32 0, name offset, count, count offsets}; the last offset is the next
section (0 = end). Worked out from the game's own files; part types as SoulsFormats documents them.
"""
import struct

PART_TYPES = {0: 'mappiece', 1: 'object', 2: 'enemy', 4: 'player', 5: 'collision', 6: 'protoboss', 8: 'navmesh',
              9: 'dummyobject', 10: 'dummyenemy', 11: 'connect'}


class Msb:
    def __init__(self, data):
        self.d = data
        self.sections = {}
        o = 0
        while True:
            count = self._i(o + 8)
            offs = [self._i(o + 12 + 4 * i) for i in range(count)]
            self.sections[self._s(self._i(o + 4))] = offs[:-1]
            if offs[-1] == 0:
                break
            o = offs[-1]
        self.models = [self._s(e + self._i(e)) for e in self.sections['MODEL_PARAM_ST']]
        self.parts = [self._part(e) for e in self.sections['PARTS_PARAM_ST']]
        self.points = [self._point(e) for e in self.sections['POINT_PARAM_ST']]

    def groups(self, p):
        """-> (places the part is shown in, places it stands for (floors)), 128 bits each"""
        w = struct.unpack_from('>8I', self.d, p['offset'] + 0x38)
        return w[:4], w[4:]

    def in_use(self):
        """Parts the game can ever show: those shown in a place some floor in use stands for. The maps also hold leftovers
        tied to a place that no floor has (much of them in m08_01)."""
        floors = [p for p in self.parts if p['type'] == 'collision' and any(self.groups(p)[1])]
        while True:
            live = [0] * 4
            for p in floors:
                live = [a | b for a, b in zip(live, self.groups(p)[1])]
            keep = [p for p in floors if any(a & b for a, b in zip(live, self.groups(p)[0]))]
            if len(keep) == len(floors):
                return [p for p in self.parts if any(a & b for a, b in zip(live, self.groups(p)[0]))]
            floors = keep

    def _i(self, o):
        return struct.unpack_from('>i', self.d, o)[0]

    def _s(self, o):
        return self.d[o:self.d.index(b'\0', o)].decode('shift_jis', 'replace')

    def _part(self, e):
        f = struct.unpack_from('>9f', self.d, e + 0x14)
        return {'name': self._s(e + self._i(e)), 'type': PART_TYPES.get(self._i(e + 4), self._i(e + 4)),
                'model': self.models[self._i(e + 12)], 'pos': f[0:3], 'rot': f[3:6], 'scale': f[6:9], 'offset': e}

    def _point(self, e):
        f = struct.unpack_from('>6f', self.d, e + 0x10)
        return {'name': self._s(e + self._i(e)), 'shape': self._i(e + 12), 'pos': f[0:3], 'rot': f[3:6]}
