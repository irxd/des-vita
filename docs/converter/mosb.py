"""FromSoftware's sound banks (MOSB cues, MOIB distances, MOWB recordings), read off the files:
  port/venv/Scripts/python tools/demake/mosb.py ds_se_c1030        lists a bank

A cue has a name such as c103005000: a letter for the kind and the number the game asks for. It plays one sound (some pick one of several);
a sound has a volume, a pitch (semitones) and tracks; a track plays one recording, or any one of several.
"""
import os, struct, sys
import numpy as np
from mapstats import GAME, read, sf

DIR = os.path.join(GAME, 'SOUND')
FILTER = np.array([[0, 0], [60, 0], [115, -52], [98, -55], [122, -60]]) / 64


class Bank:
    """cues: {name: {'sounds': [{'volume', 'pitch', 'category', 'tracks': [[recording numbers]]}], 'near', 'far', 'flat'}}"""

    def __init__(self, name):
        d, i = read(os.path.join(DIR, name + '.mosb')), read(os.path.join(DIR, name + '.moib'))
        self.waves = [e['data'] for e in sf.Bnd3(read(os.path.join(DIR, name + '.mowb'))).entries][1:]
        u = lambda o, f='I': struct.unpack_from('>' + f, d, o)[0]
        ns, nc = u(8), u(12)
        sounds, cues, _, tracks, events, refs = (u(0x30 + 4 * k) for k in range(6))
        picks, _, names = (u(0x30 + 4 * k) for k in (9, 10, 11))
        S = []
        for k in range(ns):
            o = sounds + 20 * k
            tr = []
            for t in range(d[o + 11]):
                e = events + u(tracks + u(o + 16) + 24 * t + 8)
                n = u(e + 2, 'H')
                tr.append([u(refs + u(e + 20) + 8 * j + 4, 'H') for j in range(n)])
            S.append({'volume': u(o, 'f'), 'pitch': u(o + 4, 'f'), 'category': d[o + 8], 'tracks': tr})
        self.raw, self.sounds, self.cues = d, S, {}
        order = []
        for k in range(nc):
            o = cues + 28 * k
            at, nm = u(o + 24), u(o)
            order.append((at, nm, d[o + 4:o + 24]))
        for k, (at, nm, head) in enumerate(order):
            end = order[k + 1][0] if k + 1 < nc else u(0x30 + 40) - picks
            name_ = d[names + nm:d.index(b'\0', names + nm)].decode()
            m = struct.unpack_from('>I4s4s2f', i, 16 + 28 * k)
            self.cues[name_] = {'sounds': [u(picks + j, 'H') for j in range(at, end, 12)], 'head': head, 'map': m}


def vag(data):
    """PlayStation ADPCM -> (samples as float, rate, (loop start, loop end) or None)"""
    size, rate = struct.unpack_from('>2I', data, 12)
    b = np.frombuffer(data, np.uint8, min(size, len(data) - 48) // 16 * 16, 48).reshape(-1, 16)
    nib = np.stack([b[:, 2:] & 15, b[:, 2:] >> 4], 2).reshape(len(b), 28).astype(int)
    nib = np.where(nib > 7, nib - 16, nib) * 4096.0
    out, h1, h2, start, loop = np.zeros((len(b), 28)), 0.0, 0.0, 0, None
    for k in range(len(b)):
        shift, f, flag = b[k, 0] & 15, min(b[k, 0] >> 4, 4), b[k, 1]
        if flag == 7:
            out = out[:k]
            break
        if flag & 4: start = k
        if flag & 3 == 3: loop = (start * 28, (k + 1) * 28)
        c0, c1 = FILTER[f]
        for j, x in enumerate(nib[k] / (1 << int(shift))):
            h1, h2 = x + c0 * h1 + c1 * h2, h1
            out[k, j] = h1
    return np.clip(out.reshape(-1), -32768, 32767), rate, loop


if __name__ == '__main__':
    b = Bank(sys.argv[1])
    for k, v in b.cues.items():
        print(k, v['map'], v['head'].hex(), [(round(s['volume'], 2), round(s['pitch'], 1), s['category'], s['tracks']) for s in (b.sounds[j] for j in v['sounds'])])
