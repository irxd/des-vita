"""The events of a map section: the game's own scripts, and the places, things, messages and treasures they speak of.
  port/venv/Scripts/python tools/demake/convert_event.py m08_00_00_00          after convert_ai.py (order of the enemies)
Writes port/demake/data/<map>.event.lua: the scripts and the tables; engine/event.lua runs before it (git-ignored: user's game data, never share it).
"""
import re, os, struct, sys
import numpy as np
import objects
from convert_map import bone_world, rotation
from mapstats import GAME, REPO, read, sf
from msb import Msb
from params import load_bnd

KEYSTONE_LIGHT = 99100                                       # KANAME_SFX of event_define.lua, on what TreasureDispModeChange2 names
CORPSE_LIGHT = 99000                                         # + lotItem_Rarity: the more precious, the more lights


def treasures(msb):
    """-> [(row of ItemLotParam, part)]"""
    out = []
    for e in msb.sections['EVENT_PARAM_ST']:
        if msb._i(e + 8) == 4:
            _, part, lot = struct.unpack_from('>3i', msb.d, e + msb._i(e + 20))
            if 0 <= part < len(msb.parts) and lot > 0:
                out.append((lot, msb.parts[part]))
    return out


def over(msb, p, number=90):
    """Where a numbered point of a thing is, posed as it lies there: the corpses' light hangs on 90, the chest"""
    ob = objects.Object(p['model'])
    d = next((d for d in ob.flver.dummies if struct.unpack_from('>h', d, 0x1C)[0] == number), None)
    if d is None:
        return tuple(p['pos'])
    anim = struct.unpack_from('>h', msb.d, p['offset'] + msb._i(p['offset'] + 0x5C) + 8)[0]
    m = ob.pose(max(anim, 1), bone_world(ob.flver))[struct.unpack_from('>h', d, 0x2C)[0]]
    return tuple(rotation(p['rot']) @ (m @ np.append(struct.unpack_from('>3f', d), 1))[:3] * np.array(p['scale']) + p['pos'])


def glints(msb):
    """Effects that hang on things: [(effect, position, places it is shown in, number to switch it by)]. 0.3 m: measured on the PC build, three bodies"""
    lots = load_bnd('GAMEPARAM/gameparamna.parambnd')['ItemLotParam'][1]
    out = [(CORPSE_LIGHT + lots[lot]['lotItem_Rarity'], (lambda x, y, z: (x, y + 0.3, z))(*over(msb, p)), msb.groups(p)[0], lot) for lot, p in treasures(msb)]
    for p in msb.parts:
        if p['type'] == 'object' and objects.entity(msb, p) in (1043, 1311):
            out.append((KEYSTONE_LIGHT, tuple(p['pos']), msb.groups(p)[0], objects.entity(msb, p)))
    return out


def lua(v):
    if isinstance(v, dict):
        return '{' + ','.join('[%s]=%s' % (k, lua(x)) for k, x in v.items()) + '}'
    if isinstance(v, (list, tuple)):
        return '{' + ','.join(map(lua, v)) + '}'
    return '%.6g' % v


def main(name):
    from convert_chr import CLASSES, GHOSTS
    from convert_ai import enemies, facing, plain                    # they read this module's neighbours, which read this one
    msb = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', name + '.msb')))
    P = load_bnd('GAMEPARAM/gameparamna.parambnd')
    lots, who = P['ItemLotParam'][1], P['CharaInitParam'][1]
    region = {}
    for e, p in zip(msb.sections['POINT_PARAM_ST'], msb.points):
        at, size = msb._i(e + 0x34), msb._i(e + 0x30)
        number = msb._i(e + at) if at else -1
        if number > 0:
            n = {1: 1, 2: 1, 3: 2, 5: 3}.get(p['shape'], 0)
            region[number] = [p['shape'], *p['pos'], np.radians(p['rot'][1]), *(struct.unpack_from('>%df' % n, msb.d, e + size) if n and size else ())]
    thing = {}
    for p, number, breaks, _ in objects.placed(msb):
        if number and not breaks:
            rot, spots = rotation(p['rot']), {}
            for d in objects.Object(p['model']).flver.dummies:
                pos, k = np.array(struct.unpack_from('>3f', d)), struct.unpack_from('>h', d, 0x1C)[0]
                fw = rot @ np.array(struct.unpack_from(">3f", d, 0x10))
                spots[k] = [*(rot @ pos + np.array(p['pos'])), *fw]
            thing[objects.entity(msb, p)] = [number, *p['pos'], np.radians(p['rot'][1]), spots]
    hints = []
    for e in msb.sections['EVENT_PARAM_ST']:
        if msb._i(e + 8) == 6:
            point, text = msb._i(e + msb._i(e + 16) + 4), msb._i(e + msb._i(e + 20)) & 0xFFFF
            if 0 <= point < len(msb.points):
                p = msb.points[point]
                hints.append([text, *p['pos'], np.radians(p['rot'][1])])
    items = lambda lot: [[lots[lot]['lotItemId%02d' % k], lots[lot]['lotItemNum%02d' % k]] for k in range(1, 9)
                         if lot in lots and lots[lot]['lotItemCategory%02d' % k] == 0x40000000 and lots[lot]['lotItemId%02d' % k] > 0]
    text = lambda f: plain(read(f).decode('shift_jis', 'replace'))
    out = []
    for f in ('event_define', 'global_event'):
        out.append('-- ' + f + '\n' + text(os.path.join(GAME, 'SCRIPT', f + '.lua')))
    es = {e['name'].split('\\')[-1]: e['data'] for e in sf.Bnd3(read(os.path.join(GAME, 'SCRIPT', name[:3] + '.luabnd'))).entries}
    out.append('-- the section\n' + plain(es[name + '.lua'].decode('shift_jis', 'replace')))
    phantoms = {}                                        # those the script lets appear: model, place, direction
    for p in msb.parts:
        at = p['offset'] + msb._i(p['offset'] + 0x5C)
        number = msb._i(p['offset'] + msb._i(p['offset'] + 0x58)) if p['type'] == 'enemy' else 0
        if p['type'] == 'enemy' and p['model'] == 'c0000' and re.search(r'OnWanderFade\(\s*\d+\s*,\s*%d\s*,' % number, out[-1]):
            phantoms[number] = [list(GHOSTS.values()).index(msb._i(at + 12)), *p['pos'], np.radians(facing(p))]
    out.append('HOST_READY({name="%s",region=%s,thing=%s,ghost=%s,foe=%s,hint=%s,treasure=%s,lot=%s,bonus=%s,start=%s})' % (
        name, lua(region), lua(thing), lua(phantoms), lua({who: i for i, (_, _, who) in enumerate(enemies(name, P['NpcParam'][1])) if who > 0}), lua(hints),
        lua([[lot, *p['pos']] for lot, p in treasures(msb)]), lua({lot: items(lot) for lot in (*{l for l, _ in treasures(msb)}, 10800, 10870, 10871, 10872, 10873)}),
        lua({300: P['GameAreaParam'][1][801]['bonuｓSoul_single']}),
        lua([[[who[c]['item_%02d' % k], who[c]['itemNum_%02d' % k]] for k in range(1, 11) if who[c]['item_%02d' % k] > 0] for c in CLASSES])))
    path = os.path.join(REPO, 'port', 'demake', 'data', name + '.event.lua')
    open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(out) + '\n')
    print('%s: %d regions, %d things, %d messages, %d treasures, %.0f KB' % (path, len(region), len(thing), len(hints), len(treasures(msb)), os.path.getsize(path) / 1024))


if __name__ == '__main__':
    main(sys.argv[1])
