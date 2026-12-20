"""The game's text tables (.fmg inside MSG/*.msgbnd), big-endian, UTF-16"""
import os, struct
from mapstats import GAME, read, sf


def fmg(d):
    groups, _, offs = struct.unpack_from('>3I', d, 12)
    out = {}
    for g in range(groups):
        i, a, b = struct.unpack_from('>3i', d, 0x1C + 12 * g)
        for k in range(b - a + 1):
            o = struct.unpack_from('>I', d, offs + 4 * (i + k))[0]
            if o:
                e = o
                while d[e:e + 2] != b'\0\0':
                    e += 2
                out[a + k] = d[o:e].decode('utf-16-be')
    return out


def texts(bank, language='NA_ENGLISH'):
    """-> {name of the table: {id: text}}"""
    return {e['name'].split('\\')[-1][:-4]: fmg(e['data']) for e in sf.Bnd3(read(os.path.join(GAME, 'MSG', language, bank + '.msgbnd'))).entries}
