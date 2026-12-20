"""Reads the game's effect files (.ffx, "DLSE"): a tree of states, actions and their parameters. Little-endian. Layout worked out from the
files, with the class names they hold."""
import os, struct
from mapstats import GAME, read, sf


def load_bank(*names):
    out = {}
    for n in names:
        for e in sf.Bnd3(read(os.path.join(GAME, 'SFX', 'ds_sfxbnd_%s.ffxbnd' % n))).entries:
            out[e['name'].replace('/', '\\').split('\\')[-1].lower()] = e['data']
    return out


PAIRS = {3: 'i', 5: 'i', 6: 'i', 8: 'f', 9: 'f', 10: 'f', 11: 'f', 12: 'f', 17: 'c', 18: 'c', 19: 'c', 20: 'c'}


class Effect:
    """params, params2: lists of parameters; states: [[(action number, parameters)]]. A parameter is (type, value): a number, a colour,
    a list of (seconds, value), or (number of an action or effect, its own parameters)"""
    def __init__(self, d):
        if d[:4] != b'DLSE':
            raise ValueError('not an effect')
        self.d, n, self.o = d, struct.unpack_from('<H', d, 8)[0], 10
        self.names = [None]
        for _ in range(n):
            k = self.i()
            self.names.append(d[self.o:self.o + k].decode())
            self.o += k
        self.head('FXSerializableEffect')
        if self.i():                                     # the head comes twice in some: the second one counts
            self.o = d.index(struct.pack('<H3i', 1, 4, 0, self.i()), self.o) + 10
        self.id = self.i()
        self.i(), self.i()
        for _ in range(2):
            self.vector()
        self.params, self.params2 = self.list(), self.list()
        self.head('FXSerializableStateMap')
        self.states = []
        for _ in range(self.i()):
            self.head('FXSerializableState')
            na, nt = self.i(), self.i()
            actions = []
            for _ in range(na):
                self.head('FXSerializableAction')
                actions.append((self.i(), self.list()))
            if nt:
                self.states.append(actions)
                return                                   # what ends a state is not read
            self.states.append(actions)

    def i(self):
        self.o += 4
        return struct.unpack_from('<i', self.d, self.o - 4)[0]

    def f(self):
        self.o += 4
        return struct.unpack_from('<f', self.d, self.o - 4)[0]

    def head(self, want):
        c = self.names[struct.unpack_from('<H', self.d, self.o)[0]]
        if want not in c:
            raise ValueError('%s instead of %s at %x' % (c, want, self.o))
        self.o += 2
        return self.i()

    def vector(self):
        self.o += 2
        return [self.i() for _ in range(self.i())]

    def value(self):
        c = self.names[struct.unpack_from('<H', self.d, self.o)[0]]
        self.head('Primitive')
        if 'RGBA' in c:
            return tuple(self.f() for _ in range(4))
        return self.i() if 'int32' in c else self.f()

    def list(self):
        self.head('FXSerializableParamList')
        return [self.param() for _ in range(self.i())]

    def param(self):
        at = self.o
        self.head('FXSerializableParam')
        t = self.i()
        if t in (1, 7, 13, 15, 64, 65):
            return t, self.value()
        if t in PAIRS:
            return t, [(self.value(), self.value()) for _ in range(self.i())]
        if t == 2:
            return t, [(0, self.value()) for _ in range(self.i())]
        if t == 66:
            return t, (self.i(), self.i(), self.i())
        if t in (31, 32):
            return t, (self.i(), self.list())
        if t in (38, 53):
            return t, (self.i(), self.i())
        if t in (34, 35, 36, 37, 40, 41, 59, 62, 63, 68, 69):
            return t, self.i()
        raise ValueError('parameter type %d at %x: %s' % (t, at, self.d[self.o:self.o + 24].hex(' ')))
