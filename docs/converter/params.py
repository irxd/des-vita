"""Demon's Souls PARAM tables, read with the field definitions the disc carries (PARAMDEF/*.paramdef).
  python tools/demake/params.py DRAWPARAM/a08_drawparam.parambnd m08_LightBank     prints every named row
Formats as SoulsFormats documents them (PARAM, PARAMDEF version 104, big-endian, bit fields from the top bit).
"""
import glob, os, re, struct, sys
from mapstats import GAME, read, sf

TYPES = {'s8': ('b', 1), 'u8': ('B', 1), 's16': ('h', 2), 'u16': ('H', 2), 's32': ('i', 4), 'u32': ('I', 4),
         'f32': ('f', 4)}


def cstr(b):
    return b.split(b'\0', 1)[0].decode('shift_jis', 'replace')


def load_def(data):
    count, row = struct.unpack_from('>HH', data, 8)
    head = struct.unpack_from('>h', data, 4)[0]
    fields = []
    for i in range(count):
        f = data[head + i * row:head + (i + 1) * row]
        size = struct.unpack_from('>i', f, 0x64)[0]
        fields.append((cstr(f[0x8C:0xAC]) or cstr(f[0:0x40]), cstr(f[0x40:0x48]), size, cstr(f[0:0x40])))
    return cstr(data[12:44]), fields


_defs = {}


def definitions():
    if not _defs:
        for p in glob.glob(os.path.join(GAME, 'PARAMDEF', '*.paramdef')):
            name, fields = load_def(read(p))
            _defs[name] = fields
    return _defs


def decode_row(fields, raw, at):
    out, start, bit, unit = {}, at, 0, None
    for name, typ, size, _ in fields:
        m = re.match(r'(\w+)\s*:\s*(\d+)', name)
        if m:
            n = int(m[2])
            if bit == 0 or bit + n > 8:
                unit, bit, at = raw[at], 0, at + 1
            out[m[1]] = (unit >> bit) & ((1 << n) - 1)
            bit += n
            continue
        bit = 0
        name = re.sub(r'\[\d+\]$', '', name)
        if typ in TYPES and size == TYPES[typ][1]:
            out[name] = struct.unpack_from('>' + TYPES[typ][0], raw, at)[0]
        else:
            out[name] = raw[at:at + size]
        at += size
    return out, at - start


def load_param(data):
    """-> (type name, {row id: dict})"""
    count = struct.unpack_from('>H', data, 10)[0]
    typ = cstr(data[12:44])
    fields = definitions()[typ]
    heads = [struct.unpack_from('>iii', data, 0x30 + 12 * i) for i in range(count)]
    rows = {}
    for i, (rid, off, name) in enumerate(heads):
        rows[rid], size = decode_row(fields, data, off)
        if i + 1 < count and heads[i + 1][1] - off != size:
            raise ValueError('%s: definition says %d bytes, rows are %d' % (typ, size, heads[i + 1][1] - off))
        rows[rid]['_name'] = cstr(data[name:name + 80]) if name else ''
    return typ, rows


def load_bnd(path):
    return {e['name'].split('\\')[-1].rsplit('.', 1)[0]: load_param(e['data'])
            for e in sf.Bnd3(read(os.path.join(GAME, 'PARAM', path))).entries if e['name'].endswith('.param')}


if __name__ == '__main__':
    tables = load_bnd(sys.argv[1])
    if len(sys.argv) < 3:
        for k, (t, r) in tables.items():
            print(k, t, len(r))
    else:
        for rid, r in tables[sys.argv[2]][1].items():
            if r['_name'] or len(sys.argv) > 3:
                print(rid, {k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()})
