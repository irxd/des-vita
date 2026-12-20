"""The enemies of a map and their AI, for the engine.
  port/venv/Scripts/python tools/demake/convert_ai.py m08_00_00_00
Writes <map>.pop (one line per enemy) and <area>.ai.lua: the game's own scripts and its
NpcThinkParam table (engine/ai.lua runs before them), into port/demake/data (git-ignored: user's game data, never share it).
"""
import os, re, struct, sys
from convert_chr import npc_name
from convert_map import facing
from mapstats import GAME, REPO, read, sf
from msb import Msb
from params import load_bnd


def plain(text):
    """No comments: Lua 5.1 refuses some that 5.0 takes, among them one block within another"""
    text, out, at, depth = text.replace('\r', ''), [], 0, 0
    while True:
        m = re.compile(r'\[\[|\]\]' if depth else r'"[^"\n]*"|--\[\[|--[^\n]*').search(text, at)
        if not depth:
            out.append(text[at:m.start() if m else None])
        if not m:
            break
        at = m.end()
        if depth:
            depth += 1 if m[0] == '[[' else -1
        elif m[0][0] == '"':
            out.append(m[0])
        else:
            depth = int(m[0] == '--[[')
    return re.sub(r'\n\s*\n+', '\n', ''.join(out))


def enemies(name, npc):
    """(line for the .pop file, AI number, the number event scripts know it by) of each enemy of a map"""
    msb = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', name + '.msb')))
    out = []
    live = [p['offset'] for p in msb.in_use() if p['type'] == 'collision']
    for p in msb.parts:
        if p['type'] != 'enemy' or p['model'] == 'c0000':
            continue
        at = p['offset'] + struct.unpack_from('>i', msb.d, p['offset'] + 0x5C)[0]
        who, floor = struct.unpack_from('>i', msb.d, at + 12)[0], struct.unpack_from('>i', msb.d, at + 28)[0]
        places = msb.groups(p)[0]
        if not any(places):                              # shown where the floor it stands on is
            if not 0 <= floor < len(msb.parts) or msb.parts[floor]['offset'] not in live:
                continue
            places = msb.groups(msb.parts[floor])[0]
        n = npc[who]
        out.append(('%s %.3f %.3f %.3f %.1f %d %d %x %x %x %x %d' % (npc_name(p['model'], who, npc), *p['pos'], facing(p), who, n['aiThinkId'], *places, n['getSoul']), n['aiThinkId'],
                    msb._i(p['offset'] + msb._i(p['offset'] + 0x58))))
    return out


def main(name):
    data = os.path.join(REPO, 'port', 'demake', 'data')
    P = load_bnd('GAMEPARAM/gameparamna.parambnd')
    think, npc = P['NpcThinkParam'][1], P['NpcParam'][1]
    lines, used = [l for l, *_ in enemies(name, npc)], set()
    for f in sorted(os.listdir(os.path.join(GAME, 'MAP', 'MAPSTUDIO'))):     # the table serves all sections of the area
        if re.fullmatch(name[:3] + r'_0[0-2]_00_00\.msb', f.lower()):
            used |= {t for _, t, _ in enemies(f[:-4], npc)}
    open(os.path.join(data, name + '.pop'), 'w', newline='\n').write('\n'.join(lines) + '\n')
    out = []
    es = {e['name'].split('\\')[-1]: e['data'] for e in sf.Bnd3(read(os.path.join(GAME, 'SCRIPT', name[:3] + '.luabnd'))).entries}
    first = ['ai_define.lua', 'goal_list.lua', 'logic_list.lua', 'event_list.lua']
    world = re.compile(r'event_define|global_event|m\d\d_')              # event scripts, for later
    for n in first + [n for n in es if n not in first and not world.match(n)]:
        out.append('-- ' + n + '\n' + plain(es[n].decode('shift_jis', 'replace')))
    out.append('THINK = {')
    for i in think:
        if i // 1000 in {u // 1000 for u in used}:
            out.append('[%d]={%s},' % (i, ','.join('%s=%g' % (k, v) for k, v in think[i].items() if isinstance(v, (int, float)) and k.isidentifier())))
    out.append('}\nHOST_READY()')
    open(os.path.join(data, name[:3] + '.ai.lua'), 'w', encoding='utf-8', newline='\n').write('\n'.join(out) + '\n')
    print('%s: %d enemies, think rows %s' % (name, len(lines), sorted(used)))


if __name__ == '__main__':
    main(sys.argv[1])
