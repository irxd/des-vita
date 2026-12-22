"""The screen: font, buttons, bars, frames, windows, words and item pictures, with the original's own layouts (1280 x 720).
  port/venv/Scripts/python tools/demake/convert_ui.py
Writes port/demake/data/ui.dui, title.dui (the start screen), create.dui (the making of a character) and opening.dui (the opening film's subtitles) (engine/ui.c; git-ignored: it holds the user's game data, never share it).
All pictures go into one texture, copied block by block (4 x 4 pixels), so nothing is lost and one draw call is enough.
"""
import os, re, struct
import numpy as np
from convert_chr import CLASSES, graph
from drb import Drb
from fmg import texts
from mapstats import GAME, REPO, read, sf
from msb import Msb
from params import load_bnd

WIDTH = 1024
# which windows, and which of their pieces (None: all)
BAR = lambda k: ['plate_' + k, 'bar_0_' + k, 'bar_1_' + k, k.upper() + '_endbar']
DIALOGS = {
    'F20-00': ['piece17', *BAR('hp'), *BAR('mp'), *BAR('sp'), 'icon_eye_normal', 'soul_param', 'F20-00_item', 'F20-00_arms_l', 'F20-00_arms_ｒ',
               'F20-00_magic', 'text_item_name', 'map_name', 'eye_BG_s', 'icon_eye_normal1',
               'text_magic_name', 'icon_state00', 'icon_state01'],
    'F20-01': None, 'F20_boss_HP': None, 'enemy_HP': None, 'F20_LockCursor': None,
    'F03-00': None, 'R03_21': None, 'R03_22': None, 'F10-03': None, 'F03-01': None,
    'F23_DemonDestroy': None, 'F23_YouDied': None,
    # the menu (Start): its bar, the help under it and the guide to the buttons (drawn on its own: under the bar or at the bottom), System, its question
    'R00': ['plate_menu', 'R00-00', 'R04-01'], 'R04-00': None, 'I06-00': None, 'R03-01': None, 'R03-00': None, 'R02': ['R02-04', 'R02-03', 'R02-00'], 'I02': ['I02-00', 'R02-00', 'R02-03', 'R02-04'],
    'I01': ['I02-02', 'R02-03', 'R02-00', 'R02-04'], 'I01-01': None,
    'I04': ['I04_QWC_BG', *('text%d_0%d' % (i, k) for i in range(1, 6) for k in (1, 2))],    # neutral: the ground holds the stones and the figure; the white and black ones are drawn over it
    'I02-02': ['cursor', 'sort_cursor', 'sort_list_cursor', 'data_list', *('button%d_0' % i for i in range(5)), 'list_cursor', 'i02_frame', *('Equip_frame_%d' % i for i in (1, 2, 3, 5))]}
# Options: its page (R01-00) and the default values at its right (R01-03). Left out: the pieces that stand below the screen
KEYS = [*range(11)]
DIALOGS['R01-00'] = ['title_plate1', 'title_plate2', 'title_plate3', 'text_key', 'text_screen', 'text_sound', 'plate_button11', 'plate_button12', 'button11_0', 'button11_1',
                     'text_apply', 'text_reset', *(n % k for k in KEYS for n in ('plate_button%d', 'button%d_0', 'arrow%d_0')), *('plate%02d' % k for k in range(1, 9)), 'plate9', 'plate10', 'plate11',
                     *('bar%d_0' % k for k in (2, 3, 7, 8, 9, 10)), 'text_camera1', 'text_camera2', 'text_camera3', 'text_vibration', 'text_blood', 'text_subtitles', 'text_hud', 'text_brightness',
                     'text_bgm', 'text_se', 'text_voice', 'cursor', 'parame_plate']
# the two other looks of a list: what a thing does, in Inventory (1) and in Equipment (2), and what is told of it; the Stat Guide: the names once more over the dark, its cursor, its help; how many to drop
ALIAS = {'W1': 'I01_data_simple_arms', 'A1': 'I01_data_simple_armor', 'G1': 'I01_data_simple_item', 'B1': 'I01_data_simple_arrow', 'E1': 'I01_data_add_effect',
         'W2': 'data_simple_arms', 'A2': 'data_simple_armor', 'G2': 'data_simple_item', 'B2': 'data_simple_arrow', 'E2': 'data_add_effect', 'SG': 'R02', 'SG cursor': 'cursor04'}
DIALOGS.update({**{k: None for k in ALIAS}, 'SG': DIALOGS['R02'], 'R05-00': None, 'R03-02': None})
DIALOGS['R01-03'] = [n % k for k in (1, 2, 3, 4, 5, 10, 11, 12, 14, 15, 16) for n in ('text%d',)] + ['reset%d' % k for k in (1, 2, 3, 4, 5, 10, 11, 12, 13, 14, 15)]
LIST_KIND = {'list_arms': 'w ', 'list_armor': 'a ', 'list_item': 'i ', 'list_arrow': 'r '}      # the rows of Equipment's list: weapons, armour, goods, arrows
LIST_LEFT_OUT = {'icon_price', 'text_param_price', 'blackout', 'grayout', 'text_number_reposit', 'icon_BG', 'icon_owner1',
                 'data_simple_arms', 'data_simple_armor', 'data_simple_item', 'data_simple_arrow', 'data_add_effect'}  # shops' and other modes'
GUIDE, TOLD, DOES, ARMS = 400000, 20000000, 40000000, 210000000      # the menu's words: Stat Guide; what is told of a thing, what it does (+ its number); what a class's weapon does (+ class * 10 + which, see does_())
GOODS_ROW = 7000000                                              # the menu's words for a good's row in the list: + its number
OWN_WORDS = (*ALIAS, 'R02', 'I02', 'I01', 'I04', 'R01-00', 'F23_DemonDestroy', 'F23_YouDied')
EQUIP = ('Wep_Left', 'Subwep_Left', 'Wep_Right', 'Subwep_Right', 'Helm', 'Armer', 'Gaunt', 'Leg', 'Arrow', 'Bolt', 'Accessory01', 'Accessory02')
WEAPON, ARMOUR, RING = 1000000, 2000000, 4000000                # numbers of the pictures and names of things worn: + the thing's; armour 1000000 more for women
MENU_TABS = ('icon_inventory', 'icon_equip', 'icon_status', 'icon_qwc', 'icon_option')
# the Profile List (engine/list.c), on the start screen and from the menu's Load Profile: its ground, one row that is drawn four times, and the cursor
PROFILES = {'T01-00': ['plate_menu-tab', 'icon', 'text_title', 'plate', 'cursor'], 'T01_profile': None}
DIALOGS.update({**PROFILES, 'R04-01': None})
TITLE = {'T00-00': None, 'T00-01': None, **PROFILES, 'R04-00': None, 'R04-01': None, 'R03-01': None, 'R03-01 wide': None}        # wide: for the long text when all places are taken
CREATE = {'T02-01': None, 'R04-00': None, 'R04-01': None,
          'T02-00': ['plate0%d' % i for i in range(5)] + ['cursor', 'frame_name', 'frame_sex', 'frame_architype', 'text_name', 'text_sex', 'text_architype', 'text_faceedit',
                     'text_apply', 'text_param_name', 'text_param_sex', 'text_param_architype', 'arrow0_0', 'arrow1_0', 'faceedit'],
          'T02_frame': None, 'R03-00': None, 'R03-01': None, 'T03-00': None, 'T03-01': None, 'T03-02': None, 'T03-03': None, 'T03-04': None}
# questions there: the program makes the frame larger and the buttons lower than the layout says. Read off the PC build's screen, from the layout's corner
QUESTION_FRAME, QUESTION_BUTTON = (-37, 5, 575, 327), (240, 267)
NUMBER_FRAME, NUMBER_BUTTON = (-22, -1, 553, 319), (233, 260)
WIDE_FRAME = (-75, 5, 606, 327)
CLASS_NAMES = (201005, 201001, 201006, 201007, 201002, 201004, 201003, 201008, 201009, 201010)      # in the order of CLASSES
SKIP = re.compile('cursor_button|F03_grayout|F20_icon_overweight|plate_black|light$|arrow_number_pleat_L|text_arrow_number00|scrollbar|F10_text_line_0[01]$|^text_arrow(?!_number)|F20_soul_param_BG$')
# what the buttons are called in the texts, and the button of the Vita that does it here (engine/main_vita.c)
# the Vita build has circle and cross the other way round: cross dodges and runs (the game's 'cancel'), circle acts (its 'conclusion')
BUTTONS = {'categoryChangeR': 'Ⓡ', 'categoryChangeL': 'Ⓛ', 'shortCutR': '①', 'shortCutL': 'Ⓛ+①', 'cancel': '④', 'conclusion': '③', 'commando': '②',
           'spinReset': 'Touch Screen', 'viewChange': '①', 'selectLR': '㊨', 'selectUD': '⑮', 'selectU': '㊤', 'selectD': '㊦', 'slectMenuSwitch': '⑥', 'selectAll': '⑤'}
# a PS TV's controller has all the buttons of the PS3's, so there they are the game's own; what then differs is stored a second time, under its number + TV
TV_BUTTONS = {'categoryChangeR': '⑦', 'categoryChangeL': '⑨', 'shortCutR': '⑧', 'shortCutL': '⑩', 'spinReset': '⑪'}
TV = 1 << 31
ONLY_VITA, ONLY_TV = 16, 32                                  # flags of a piece
# there too circle takes and cross goes back, as in the game (the original's American disc has them the other way round)
CREATE_BUTTONS = {**BUTTONS, 'selectLR': '⑭', 'spin': '⑰'}
EVENT, BLOOD, DIALOG, NPC, ITEM, MENU, FILM = range(7)
NINE = ['piece%d' % i for i in range(8, 17)]


def rgba(h):
    return struct.unpack('<I', bytes.fromhex(h) if isinstance(h, str) else h)[0]


class Atlas:
    def __init__(self):
        self.tex, self.done, self.x, self.y, self.shelf, self.rows = {}, {}, 1, 0, 0, np.zeros((1024, WIDTH // 4, 16), np.uint8)
        for bank in ('MENU/menu.tpf', 'MENU/icon.tpf', 'FONT/NA_ENGLISH/dsfont24.tpf', 'FONT/NA_ENGLISH/talkfont24.tpf'):
            for t in sf.Tpf(read(os.path.join(GAME, bank))).textures:
                self.tex[t['name']] = t
        self.rows[0, 0] = np.frombuffer(b'\xff\xff' + b'\0' * 6 + b'\xff' * 4 + b'\0' * 4, np.uint8)     # a white block, for plain colours
        self.shelf = 1

    def blocks(self, name):
        t = self.tex[name]
        w, h = (t['w'] + 3) // 4, (t['h'] + 3) // 4
        if sf.TPF_BC[t['format']] == 3:
            return np.frombuffer(t['data'], np.uint8)[:w * h * 16].reshape(h, w, 16)
        if sf.TPF_BC[t['format']] != 1:
            raise ValueError(name)
        d = np.frombuffer(t['data'], np.uint8)[:w * h * 8].reshape(-1, 8)
        out = np.zeros((len(d), 16), np.uint8)
        out[:, 0:2], out[:, 8:] = 255, d
        c = d[:, :4].copy().view('<u2')
        for i in np.nonzero(c[:, 0] <= c[:, 1])[0]:          # three colours and nothing: ends swapped, the middle a little off
            idx = int.from_bytes(d[i, 4:].tobytes(), 'little')
            new = alpha = 0
            for k in range(16):
                v = idx >> 2 * k & 3
                new |= (1, 0, 2, 0)[v] << 2 * k
                alpha |= (v == 3) << 3 * k                    # index 1 is the second end: 0
            out[i, :2] = 255, 0
            out[i, 2:8] = np.frombuffer(alpha.to_bytes(6, 'little'), np.uint8)
            out[i, 8:10], out[i, 10:12] = d[i, 2:4], d[i, :2]
            out[i, 12:] = np.frombuffer(new.to_bytes(4, 'little'), np.uint8)
        return out.reshape(h, w, 16)

    def cut(self, name, box):
        """-> left, top, right, bottom in pixels of the whole picture"""
        src = self.blocks(name)
        l, t, r, b = min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])
        x0, y0, x1, y1 = max((l - 1) // 4, 0), max((t - 1) // 4, 0), min((r + 4) // 4, src.shape[1]), min((b + 4) // 4, src.shape[0])
        key = name, x0, y0, x1, y1
        if key not in self.done:
            w, h = x1 - x0, y1 - y0
            if self.x + w > WIDTH // 4:
                self.x, self.y, self.shelf = 0, self.y + self.shelf, 0
            self.rows[self.y:self.y + h, self.x:self.x + w] = src[y0:y1, x0:x1]
            self.done[key] = self.x, self.y
            self.x, self.shelf = self.x + w, max(self.shelf, h)
        ax, ay = self.done[key]
        return tuple(v + 4 * d for v, d in zip((l, t, r, b), (ax - x0, ay - y0) * 2))


def nine(pieces, box):
    """a frame of nine pieces, its corners as they are, the rest stretched"""
    W, H = max(p[2][2] for p in pieces), max(p[2][3] for p in pieces)
    xs = sorted({p[2][0] for p in pieces} | {W}), sorted({p[2][1] for p in pieces} | {H})
    if len(pieces) != 9:
        return [(*p[:2], tuple(v + box[i & 1] for i, v in enumerate(p[2])), *p[3:]) for p in pieces]
    out = []
    for p in pieces:
        b = []
        for k, (full, size) in enumerate(((W, box[2] - box[0]), (H, box[3] - box[1]))):
            cols = xs[k]
            first, last = cols[1] - 1, full - cols[2]
            at = (0, first, size - last, size)
            c = cols.index(p[2][k])
            b.append((box[k] + at[c], box[k] + at[c + 1]))
        out.append((*p[:2], (b[0][0], b[1][0], b[0][1], b[1][1]), *p[3:]))
    return out


def tag_of(name, p):
    return p + ' ' if name == 'I02-00' and p[:6] == 'button' else ''          # Equipment's slots: each its own


def flat(drb, names, name, want=None, depth=0):
    """a window with all windows inside it: [(piece, kind, box, more)]"""
    out = []
    name, wide = name.split(' ')[0], name.endswith(' wide')
    for p, kind, box, more, _ in drb.dialogs[name]:
        p = {'arrow_number_pleat_R': 'arrows ground', 'text_arrow_number0１': 'arrows'}.get(p, p)
        if name in ('data_list', 'I01_data_list') and p[:11] == 'Equip_frame':
            p = 'line ' + p                                  # between the rows, not there while one thing is told of
        if name[-4:] == 'arms':                              # shorter names: the engine's end after 23 letters
            p = re.sub('^text_param_proper_([a-z]+)$', r'need \1', re.sub('^text_param_proper_([a-z]+)1$', r'ill \1', p.replace('text_param_Bonus_', 'bonus ')))
        p = p.replace('text_param_tolerance_', 'ill ')
        if name[:5] == 'R03-0' and re.search('button|gradation|cursor', p):
            y = NUMBER_BUTTON if name == 'R03-02' else QUESTION_BUTTON
            box = (box[0], y[0], box[2], y[1])
        if name[:5] == 'R03-0' and p == 'text_message':
            box = (box[0] - 30, 52, box[2] + 30, 128) if name == 'R03-02' else (box[0], 49, box[2], 181)
        if name[:5] == 'R04-0' and p in ('text_key-guide', 'text_help') or p == 'text_details':
            kind = 'Text'
        if p in LIST_LEFT_OUT and (name in LIST_KIND or name in ('list_set', 'button_item_select', 'I01_03')):
            continue
        if (want and p not in want) or (SKIP.search(p) and not want) or kind in ('Null', 'ScrollText', 'Mask', 'MonoFrame') or box[1] > 720 or box[3] < 0 or box[0] >= 1280:
            continue
        if name == 'R00-00' and p == 'icon_select':          # the program's: the chosen tab's picture, so one of five in its place
            tab = {q: m for q, _, _, m, _ in drb.dialogs[name]}
            out += [('icon_select%d' % k, 'Sprite', box, tab[t]) for k, t in enumerate(MENU_TABS)]
            continue
        if kind != 'Dialog':
            out.append((p, kind, box, more))
            continue
        child, scale = int(more[:4], 16), more[7] == '1'
        inner = flat(drb, names, names[child], None, depth + 1)
        if names[child] == 'F20_icon_BG2':                   # the dark ground of an icon: three strips as high as the box
            w, h = box[2] - box[0], box[3] - box[1]
            cut = (0, 30, w - 30, w)
            out += [(q[0], q[1], (box[0] + cut[i], box[1], box[0] + cut[i + 1], box[1] + h), q[3]) for i, q in enumerate(inner)]
        elif p in ('cursor', 'sort_cursor', 'sort_list_cursor') and name in ('I01_03', 'I02-02'):      # on the chosen row's picture; yellow, on what is being moved
            y = 104 if name == 'I01_03' else 7
            out.append(({'cursor': 'picture_cursor'}.get(p, p), inner[0][1], (90, y, 727, y + 94) if p == 'sort_list_cursor' else (15, y, 77, y + 94), inner[0][3]))
        elif names[child] == 'cursor01' and name != 'T00-01':
            out.append((p, inner[0][1], box, inner[0][3]))
            if name == 'T02-00':                             # and on the last button, which is higher
                out.append(('cursor_ok', inner[0][1], (128, 592, 383, 632), inner[0][3]))
            if name == 'I02-00':                             # and on the narrower slots of goods, arrows and rings
                out.append(('cursor_small', inner[0][1], (328, 84, 378, 160), inner[0][3]))
            if name == 'R01-00':                             # on a row's name, and on OK and DEFAULT, which are higher
                out[-1] = (p, inner[0][1], (285, 154, 555, 184), inner[0][3])
                out.append(('cursor_ok', inner[0][1], (285, 599, 555, 639), inner[0][3]))
            if name == 'I01-01':                             # the command window's: on its first button, not where the layout keeps it
                out[-1] = (p, inner[0][1], (496, 255, 786, 291), inner[0][3])
            if name == 'T03-00':                             # and on "Random" and "Default", which are shorter
                out.append(('cursor_in', inner[0][1], (290, *box[1:]), inner[0][3]))
        elif names[child] == 'arrowlr2':                     # made for a box of 270: the right one keeps its distance from the edge
            out += [(p, q[1], tuple(v + (box[i & 1] if i & 1 or k == 0 else box[2] - 270) for i, v in enumerate(q[2])), q[3]) for k, q in enumerate(inner)]
        elif names[child][:14] == 'option_frame01' or names[child][:14] == 'option_frame02':      # beside a title: its upper edge and its right one, as wide and high as the box
            w, h = box[2] - box[0], box[3] - box[1]
            out += [(inner[0][0], inner[0][1], (box[0], box[1], box[2], box[1] + 12), inner[0][3]), (inner[1][0], inner[1][1], (box[2] - 2, box[1] + 12, box[2], box[1] + h), inner[1][3])]
        elif names[child] in ('evaluation_frame', 'T03_faceframe'):            # its right and lower edges go where the box ends
            size = [392, 275] if names[child] == 'T03_faceframe' else [max(q[2][k] for q in inner) for k in (2, 3)]
            out += [(q[0], q[1], tuple(box[i & 1] + v if v < size[i & 1] / 2 else box[2 + (i & 1)] - size[i & 1] + v for i, v in enumerate(q[2])), q[3]) for q in inner]
        elif names[child] == 'option_frame03':               # its end stays at the end of the box
            w = box[2] - box[0]
            out += [(q[0], q[1], (box[0] + (w - 140) * k, box[1], box[0] + (w if k else w - 140), box[1] + 30), q[3]) for k, q in enumerate(inner)]
        elif name == 'R00-00' and p in ('cursor', 'stay_cursor'):     # the glow behind the chosen tab: spread over the whole box
            out += [(p + ' ' + q[0], q[1], box, q[3]) for q in inner]
        elif names[child] == 'button_item_equip':           # made 64 x 96: drawn as big as its slot
            sx, sy = (box[2] - box[0]) / 64, (box[3] - box[1]) / 96
            out += [(tag_of(name, p) + q[0], q[1], (box[0] + q[2][0] * sx, box[1] + q[2][1] * sy, box[0] + q[2][2] * sx, box[1] + q[2][3] * sy), q[3]) for q in inner]
        elif names[child] == 'general_frame':
            out += nine(inner, box if name == 'I01-01' else WIDE_FRAME if wide else NUMBER_FRAME if name == 'R03-02' else QUESTION_FRAME)
        elif p[:7] == 'iconset':                             # the first three lines' icons for a bow, a catalyst, a talisman
            out += [({'B': 'bow ', 'c': 'cat ', 'm': 'mir '}[p[8]] + q[0], q[1], tuple(v + box[i & 1] for i, v in enumerate(q[2])), q[3]) for q in inner]
        elif scale:
            out += nine(inner, box)
        else:
            tag = {'F20-00_item': 'item ', 'F20-00_magic': 'magic ', 'F20-00_arms_l': 'left ', 'F20-00_arms_ｒ': 'right ', 'T03_slider00': '0 ', 'T03_slider01': '1 '}.get(p, 'cursor ' if name == 'T00-01' else '')
            if name == 'R00-00' and p in ('cursor', 'stay_cursor', 'keyguide_l2', 'keyguide_r2', 'R00_arrowlr'):
                tag = p + ' '
            if name == 'R01-00' and p[:5] in ('arrow', 'butto'):     # "3 text" is the fourth row's value, "3 arrow_left..." its arrow
                tag = re.sub('[^0-9].*', '', p.lstrip('arowbutn')) + ' '
            if name == 'R01_arrowlr':
                tag = p[6:] + ' '
            if name == 'R02':                                # the Status page's three panes: left, middle, right
                tag = {'R02-04': 'L ', 'R02-03': 'M ', 'R02-00': 'R '}[p]
            if name == 'I02':
                tag = {'R02-00': 'R ', 'R02-03': 'M ', 'R02-04': 'L ', 'I02-00': 'G '}.get(p, '')
            if name == 'I01':                                # Inventory: the list (I01_03) and the middle pane of Status
                tag = {'R02-00': 'R ', 'R02-03': 'M ', 'R02-04': 'L '}.get(p, '')
            if name == 'R03-02' and p[:5] == 'arrow':
                tag = p + ' '
            if name in ('data_list', 'I01_data_list'):       # its rows: "0w text_param_name" and the like
                tag = p[4:]
            if name == 'list_set':
                tag = LIST_KIND.get(p, '')
            if name in ('I02-02', 'I01_03') and p[:6] == 'button':
                tag = 'b' + p[6] + ' '
            if name == 'I02-00' and p[:6] == 'button':       # Equipment's slots: each its own
                tag = p + ' '
            if name == 'T03-03' and p[:4] == 'list':         # the rows of sliders: "0 slider" is the first one's knob
                tag = p[4] + ' '
            out += [(tag + q[0], q[1], tuple(v + box[i & 1] for i, v in enumerate(q[2])), q[3]) for q in inner]
    return out


def message(name, pieces):
    """What a message on the ground says: the program makes the window (F03-01) larger than the layout says, and puts it near the top. Read off the PC build's screen"""
    if name != 'F03-01':
        return pieces
    x, y, out = (94, 124, 1156, 1186), (110, 140, 217, 247), []
    line = {'Message_frame2': (120, 127), 'Equip_frame_6': (194, 131), 'Message_frame1': (1081, 127), 'Message_frame4': (120, 219), 'Equip_frame_1': (194, 221), 'Message_frame3': (1081, 219)}
    for q in pieces:
        w, h = q[2][2] - q[2][0], q[2][3] - q[2][1]
        if q[0] in line:
            a, b = line[q[0]]
            out.append((*q[:2], (a, b, 1083 if q[0][0] == 'E' else a + w, b + h), *q[3:]))
        elif q[0][:5] == 'piece':
            k = int(q[0][5:]) - 8
            out.append((*q[:2], (x[k % 3], y[k // 3], x[k % 3 + 1], y[k // 3 + 1]), *q[3:]))
    return out


def spread(pieces):
    """The dark background of a window is nine pieces, piece8 to piece16, in their own size: the program spreads them over the frame"""
    at = {p[0]: p[2] for p in pieces}
    if not all(k in at for k in ('piece8', 'piece16', 'Message_frame1', 'Message_frame2', 'Message_frame3')):
        return pieces
    x0, y0 = at['piece8'][:2]
    x1, y1 = at['Message_frame1'][2] + at['Message_frame2'][0] - x0, at['Message_frame3'][3] + at['Message_frame2'][1] - y0
    xs = [x0, at['piece8'][2], x1 - (at['piece10'][2] - at['piece10'][0]), x1]
    ys = [y0, at['piece8'][3], y1 - (at['piece16'][3] - at['piece16'][1]), y1]
    out = []
    for p, kind, box, more in pieces:
        if p in NINE:
            k = NINE.index(p)
            box = (xs[k % 3], ys[k // 3], xs[k % 3 + 1], ys[k // 3 + 1])
        out.append((p, kind, box, more))
    return out


def status(P, k, bare=0):
    """The Status page's numbers for class k, as its original shows them, '|' between them: the eight stats and the soul level; stamina;
    the weight worn and carried with what it can bear (the program adds its goods to what is carried); what each hand does with each weapon;
    defences with the part the stats give in brackets; resistances; the ring's number, -1: none; then, for the engine
    when the hands hold something else: what an empty hand does, and the weights of the four slots' weapons. Measured on the PC build (docs/NOTES.md,
    2026-12-18) by changing the stats in its memory: 32 sets of stats, the ten classes' among them, all to the point.
    bare: what is taken off, a bit each: helmet, armour, gloves, leggings, ring"""
    who, G, W, A = P['CharaInitParam'][1][CLASSES[k]], P['CalcCorrectGraph'][1], P['EquipParamWeapon'][1], P['EquipParamAccessory'][1]
    st = [who['base' + n] for n in ('Vit', 'Wil', 'End', 'Str', 'Dex', 'Mag', 'Fai', 'Luc')]
    vit, end, st_, dex, fai, luc, total = st[0], st[2], st[3], st[4], st[6], st[7], sum(st)
    worn = [P['EquipParamProtector'][1][who['equip_' + n]] for i, n in enumerate(('Helm', 'Armer', 'Gaunt', 'Leg')) if not bare >> i & 1]
    hands = [W.get(who['equip_' + n]) for n in ('Wep_Right', 'Subwep_Right', 'Wep_Left', 'Subwep_Left')]
    ring = None if bare & 16 else A.get(who['equip_Accessory01'])
    arms = sum(w['weight'] for w in hands if w)
    weight = sum(a['weight'] for a in worn) + arms + (ring['weight'] if ring else 0)
    has = sum(P['EquipParamProtector'][1][who['equip_' + n]]['weight'] for n in ('Helm', 'Armer', 'Gaunt', 'Leg')) + arms + A.get(who['equip_Accessory01'], {'weight': 0})['weight']       # what is taken off is still carried

    def rating(w):                                       # with a bow strength counts half as much again
        bow = w and w['weaponCategory'] == 10                                       # an empty hand: the fists'. Rounded down. Short of the strength a weapon asks: not known, see the notes
        w = w or W[100300]
        g = G[w['correctType']]
        return int(w['attackBasePhysics'] * (1 + w['correctStrength'] / 100 * graph(g, st_ * (1.5 if bow else 1)) / 100 + w['correctAgility'] / 100 * graph(g, dex) / 100))
    part = lambda x: int(graph(G[102], x) + 0.5)
    phys, magic, fire = part(total), part(0.8 * total + 1.6 * fai), part(0.8 * total + 1.6 * end)
    armour = lambda f: sum(f(a) for a in worn)
    base = armour(lambda a: a['defensePhysics'])
    cut = [int(armour(lambda a: a['defensePhysics'] * (100 + a['defense' + n]) / 100)) + phys for n in ('Blow', 'Slash', 'Thrust')]
    res = [int(armour(lambda a: a['resist' + n]) + graph(G[g], x) + 0.5) for n, g, x in (('Blood', 112, end), ('Poison', 110, end), ('Disease', 111, luc))]
    out = [*st, total - 80, 71 + 2 * end, '%.1f' % weight, '%.1f' % (29 + end), '%.1f' % has, '%.1f' % (70 + 2 * vit), *map(rating, hands),
           '%d(%d)' % (base + phys, phys), *cut, '%d(%d)' % (armour(lambda a: a['defenseMagic']) + magic, magic),
           '%d(%d)' % (armour(lambda a: a['defenseFire']) + fire, fire), *res, who['equip_Accessory01'] if ring else -1, rating(None), *('%.1f' % (w['weight'] if w else 0) for w in hands)]
    return '|'.join(map(str, out))


def weapon_does(P, c, i, items):
    """What a weapon does, '|' between: its kind; which icons, names and numbers the first three lines have (- an attack's, b a bow's, c a catalyst's, m a
    talisman's); the three lines' values and what the stats add; letters of the four stats' bonus; blood, poison, plague, ?; guard; stats needed; durability;
    weight. Measured on the PC build by changing a weapon in its memory (docs/NOTES.md, 2026-12-19)"""
    w, g = P['EquipParamWeapon'][1][i], P['CalcCorrectGraph'][1]
    g = g[w['correctType']]
    bow = w['weaponCategory'] == 10
    part = lambda stat, x: w['correct' + stat] / 100 * graph(g, x) / 100
    phys, magic, faith = part('Strength', c['baseStr'] * (1.5 if bow else 1)) + part('Agility', c['baseDex']), part('Magic', c['baseMag']), part('Faith', c['baseFai'])
    lines = [(w['attackBase' + n], '%+d' % int(w['attackBase' + n] * r)) for n, r in (('Physics', phys), ('Magic', magic + faith), ('Fire', 0))]
    kind = 'b' if bow else 'm' if w['enableMiracle'] else 'c' if w['enableMagic'] else '-'
    if kind != '-':
        lines = [('', int(50 * (100 + w['bowDistRate']) / 100) if bow else int(100 * (1 + (faith if kind == 'm' else magic))))] + lines[:2]
    letter = lambda v: next((n for most, n in ((0, '-'), (20, 'E'), (50, 'D'), (80, 'C'), (100, 'B'), (140, 'A')) if v <= most), 'S')
    ill = [0] * 4
    for k in range(3):
        s = P['SpEffectParam'][1].get(w['spEffectBehaviorId%d' % k])
        for j, n in enumerate(('registBlood', 'registPoizon', 'registIllness')) if s else ():
            if s.get(n, 0) > 0:                              # all it takes in the end
                ill[j] = int(s['changeHpPoint'] * s['effectEndurance'] / (s['motionInterval'] or 1) + 0.5)
    return '|'.join(map(str, [items['武器説明'][i], kind, *(x for l in lines for x in l), *(letter(w['correct' + n]) for n in ('Strength', 'Agility', 'Magic', 'Faith')), *ill,
                              '%.1f/%.1f' % (w['physGuardCutRate'], w['magGuardCutRate']), w['staminaGuardDef'], *(w['proper' + n] for n in ('Strength', 'Agility', 'Magic', 'Faith')),
                              '%d/%d' % (w['durability'], w['durabilityMax']), '%.1f' % w['weight']]))


def protects(a, kind):
    """What a piece of armour does: who can wear it; defence, and against blows, slashes, thrusts, magic, fire; blood, poison, plague; durability; weight"""
    p = a['defensePhysics']
    return '|'.join([kind or '', *('%.1f' % x for x in (p, *(p * (100 + a['defense' + n]) / 100 for n in ('Blow', 'Slash', 'Thrust')), a['defenseMagic'], a['defenseFire'],
                                                       a['resistBlood'], a['resistPoison'], a['resistDisease'])), '%d/%d' % (a['durability'], a['durabilityMax']), '%.1f' % a['weight']])


def others(say, tables, items, at):
    """the texts of the game itself, and the pictures of its things"""
    for i in (10010100, 10010101, 10010102, 10010103, 10010180, 10010401, 10010403, 84000000, 50000210):
        say(EVENT, i, tables['イベントテキスト'][i])
    for i in range(1, 7):
        say(DIALOG, i, tables['ダイアログ'][i])
    say(NPC, 1030, items['NPC名'][1030])
    for i in (1, 2, 4, 5, 7, 6900, 6901, 6902):            # the menu: names of its pages, System's buttons; help and guides as 100000 and 200000 + their number
        say(MENU, i, tables['インゲームメニュー'][i])
    for i in (*range(10001, 10006), 14000, 16500, 16501, 16502):
        say(MENU, 100000 + i, tables['一行ヘルプ'][i])
        say(MENU, 200000 + i, tables['キーガイド'][i])
    for i in (16500, 45200):                                # 45200: saving failed
        say(DIALOG, i, tables['ダイアログ'][i])
    for i in (*range(1001, 1009), 1104, 1105, 1106, 1107, 1122, *range(1123, 1136), 1210, 1215, 1216):      # the Status page's names
        say(MENU, i, tables['メニュー共通テキスト'][i])
    for i in (32000, 32001, 32002, 32110, 32111):
        say(MENU, i, tables['メニューその他'][i])
    for i in (*range(2001, 2005), 2011, 2012, 2013, 2014, 2020, 2030):    # Equipment's slots
        say(MENU, i, tables['インゲームメニュー'][i])
    for i in (1010, 1011, 1012, 1013, *range(5001, 5006), *range(5011, 5016)):     # Inventory's command window; World Tendency's areas
        say(MENU, i, tables['インゲームメニュー'][i])
    for i in (*range(11000, 11008), 12000, 12001, 15000):
        say(MENU, 100000 + i, tables['一行ヘルプ'][i])
        say(MENU, 200000 + i, tables['キーガイド'][i])
    for i in (6000, 6002, 6003, 6004, 6006, 6100, 6101, 6102, 6103, 6200, 6202, 6203, 6204, 6400, 6401, 6500, 6501, 6504, 6505, 6507, 11021, 11022, 11041, 11042):     # Options; the lines under "The demon was destroyed" and "You died"
        say(MENU, i, tables['インゲームメニュー'][i])
    say(MENU, 6104, 'HUD')      # the layout has it as plain letters
    for i in (16000, 16003, 16005):
        say(MENU, 100000 + i, tables['一行ヘルプ'][i])
        say(MENU, 200000 + i, tables['キーガイド'][i])
    for i in (16000, 16001):
        say(DIALOG, i, tables['ダイアログ'][i])
    for i in (2200, 2202, *range(2311, 2317), 2321, 2344, 2345, 2351, 2352, 2411, *range(2421, 2427), 2431):      # what a thing does, line by line
        say(MENU, i, tables['メニュー共通テキスト'][i].replace('─', '%'))
    for i in (*range(1000, 1012), *range(1100, 1107), *range(1200, 1213)):       # the Stat Guide, its three columns
        say(MENU, GUIDE + i, tables['項目ヘルプ'][i])
    for i in (11000, 11002, 11003):
        say(DIALOG, i, tables['ダイアログ'][i])
    P = load_bnd('GAMEPARAM/gameparamna.parambnd')
    goods, lots = P['EquipParamGoods'][1], P['ItemLotParam'][1]
    want = {lots[i]['lotItemId%02d' % k] for i in (*range(10300, 10400), *range(10800, 10880)) if i in lots for k in range(1, 9)
            if lots[i]['lotItemCategory%02d' % k] == 0x40000000 and lots[i]['lotItemId%02d' % k] > 0}
    who, wep = [P['CharaInitParam'][1][c] for c in CLASSES], P['EquipParamWeapon'][1]
    want |= {w['item_%02d' % k] for w in who for k in range(1, 11) if w['item_%02d' % k] > 0}
    for k in range(len(CLASSES)):                            # the Status page: each class's name and numbers, the ring's name
        say(MENU, 300 + k, tables['テキスト表示用タグ一覧'][CLASS_NAMES[k]])
        for bare in range(32):                               # for every way to be undressed
            say(MENU, 200000000 + k * 100 + bare, status(P, k, bare))
        if who[k]['equip_Accessory01'] > 0:
            say(ITEM, 200000 + who[k]['equip_Accessory01'], items['アクセサリ名'][who[k]['equip_Accessory01']])
    for i in want:                                           # what the goods weigh, in thousandths
        say(MENU, 500000 + i, str(round(goods[i]['weight'] * 1000)))

    def picture(i):                                          # 64 x 96 each, 16 in a row
        sheet, k = ('Icon%d0' % (i // 1000), i % 1000) if i >= 1000 else ('Icon%02d' % (i // 160), i % 160)
        x, y = k % 16 * 64, k // 16 * 96
        return at.cut(sheet, (x + 1, y + 1, x + 63, y + 95))
    things = [(10 * c + k, 0, 0, *picture(wep[w['equip_' + slot]]['iconId'])) for c, w in enumerate(who)      # 1, 2: what the hands hold; 3: the other weapon
              for k, slot in ((1, 'Wep_Right'), (2, 'Wep_Left'), (3, 'Subwep_Right'))]
    for i in sorted({w['equip_Spell_0%d' % k] for w in who for k in (1, 2)} - {-1, 0}):      # 100000 and the spell's number
        things.append((100000 + i, 0, 0, *picture(P['Magic'][1][i]['iconId'])))
        say(ITEM, 100000 + i, items['魔法名'][i])
    for i in (3005, 3013):                                   # small ones for what lasts: against fire, and the ring that brings mana back. 7 in a row, 33 x 50 each
        x, y = i % 1000 % 7 * 33, i % 1000 // 7 * 50
        things.append((100000 + i, 0, 0, *at.cut('Icon30', (x + 1, y + 1, x + 31, y + 47))))
    arm, rings = P['EquipParamProtector'][1], P['EquipParamAccessory'][1]
    seen = lambda i: any(t[0] == i for t in things)
    for i in want:
        say(MENU, TOLD + i, items['アイテムうんちく'][i] or '')
    for k, c in enumerate(who):
        for w, n in enumerate(('Wep_Right', 'Subwep_Right', 'Wep_Left')):
            if c['equip_' + n] in wep:
                say(MENU, ARMS + 10 * k + w, weapon_does(P, c, c['equip_' + n], items))
    for i in want:                                           # rows of Equipment's list: what it says, its weight
        say(MENU, GOODS_ROW + i, '%s|%.1f|%d|%d|%d|%d|%d' % (items['アイテム説明'][i] or '', goods[i]['weight'], goods[i]['goodsType'], goods[i]['sortId'],
                                                       goods[i]['goodsUseAnim'], goods[i]['goodsType'] == 0 and goods[i]['behaviorId'] >= 0, goods[i]['isDrop']))      # its kind, its place, how it is used (0 eaten, 9 crushed), if it can be, if it can be dropped
    say(ITEM, WEAPON + 100300, items['武器名'][100300])       # No Equipment
    for k, c in enumerate(who):                              # what each class wears, by slot (EQUIP): the numbers of their pictures and names, and how many arrows
        line = []
        for n in EQUIP:
            i = c['equip_' + n]
            if i < 0 or n in ('Helm', 'Armer', 'Gaunt', 'Leg') and not arm[i]['equipModelId']:      # bare skin is an armour, too
                line.append(0)
            elif n[:3] in ('Wep', 'Sub', 'Arr', 'Bol'):
                line.append(WEAPON + i)
                w = wep[i]                                   # its row in the list: kinds of attack it has, attack, guard, durability, weight
                say(MENU, WEAPON + i, '%s|%d|%d|%d|%.1f' % (''.join('01'[bool(w.get('is%sAttackType' % t))] for t in ('Normal', 'Blow', 'Slash', 'Thrust')),
                                                             w['attackBasePhysics'], w['physGuardCutRate'], w['durabilityMax'], w['weight']))
                say(MENU, TOLD + WEAPON + i, items['武器うんちく'][i] or '')
                if n[:3] in ('Arr', 'Bol'):
                    say(MENU, DOES + WEAPON + i, '|'.join(map(str, (items['武器説明'][i], w['attackBasePhysics'], w['attackBaseMagic'], w['attackBaseFire'], '%.1f' % w['weight']))))
                if not seen(WEAPON + i): things.append((WEAPON + i, 0, 0, *picture(wep[i]['iconId'])))
                say(ITEM, WEAPON + i, items['武器名'][i])
            elif n[:3] == 'Acc':
                line.append(RING + i)
                say(MENU, RING + i, '%s|%.1f' % (items['アクセサリ説明'][i] or '', rings[i]['weight']))
                say(MENU, TOLD + RING + i, items['アクセサリうんちく'][i] or '')
                if not seen(RING + i): things.append((RING + i, 0, 0, *picture(rings[i]['iconId'])))
                say(ITEM, RING + i, items['アクセサリ名'][i])
            else:
                line.append(ARMOUR + i)
                say(MENU, ARMOUR + i, '%d|%d|%.1f' % (arm[i]['defensePhysics'], arm[i]['durabilityMax'], arm[i]['weight']))
                say(MENU, TOLD + ARMOUR + i, items['防具うんちく'][i] or '')
                say(MENU, DOES + ARMOUR + i, protects(arm[i], items['防具説明'][i]))
                for sex, icon in ((0, 'iconIdM'), (1, 'iconIdF')) if not seen(ARMOUR + i) else ():
                    things.append((ARMOUR + 1000000 * sex + i, 0, 0, *picture(arm[i][icon])))
                say(ITEM, ARMOUR + i, items['防具名'][i])
        line += [c['arrowNum'], c['boltNum']]
        say(MENU, 320 + k, ' '.join(map(str, line)))
    for i in sorted(want):
        does = P['SpEffectParam'][1].get(P['BehaviorParam'][1].get(goods[i]['behaviorId'], {}).get('spEffectId'), {})      # health and souls it gives
        things.append((i, -does.get('changeHpPoint', 0), does.get('soul', 0), *picture(goods[i]['iconId'])))
        say(ITEM, i, items['アイテム名'][i])
    for m in range(3):
        b = Msb(read(os.path.join(GAME, 'MAP', 'MAPSTUDIO', 'm08_0%d_00_00.msb' % m)))
        for e in b.sections['EVENT_PARAM_ST']:
            if b._i(e + 8) == 6:
                i = b._i(e + b._i(e + 20)) & 0xFFFF
                if i in tables['血文字']:
                    say(BLOOD, i, tables['血文字'][i])
    return things


def main(what='ui'):
    title, film, create = (what == w for w in ('title', 'opening', 'create'))
    drb, at, tables, items = Drb(), Atlas(), texts('menu'), texts('item')
    names = list(drb.dialogs)
    pieces, dialogs = bytearray(), bytearray()
    n = 0
    for d, want in ({} if film else TITLE if title else CREATE if create else DIALOGS).items():
        first = n
        for p, kind, box, more in (message if d == 'F03-01' else lambda _, q: spread(q))(d, list(flat(drb, names, ALIAS.get(d, d), want))):
            if d == 'SG' and not re.match('[LMR] (icon[0-9]+$|text_param-name)', p):
                continue
            if d == 'SG cursor':
                box = (0, 0, 366, 31)
            uv, flags, add, colours, font, align, space = (2, 2, 2, 2), 0, 0, [0xFFFFFFFF] * 4, 0, 0, 0
            whole = None                                     # the same piece for a PS TV, when it is another there
            if kind == 'Sprite':
                if more[0] == 'Title' and not more[2] >> 8:      # most of it is black: only the rows with letters
                    lit = np.nonzero(at.blocks('Title')[:box[3] // 4, :, 8:12].any((1, 2)))[0]
                    y0, y1 = int(lit[0]) * 4, int(lit[-1]) * 4 + 4
                    box, more = (box[0], y0, box[2], y1), ('Title', (more[1][0], y0, more[1][2], y1), *more[2:])
                if more[0] == 'SYSTEX_MENU_FACE':            # the picture of the face: drawn by the program
                    continue
                if d == 'R00' and p[:8] == 'keyguide':       # L2 and R2 beside the tabs: the Vita's are L and R, so without the 2
                    whole = box, at.cut(more[0], more[1])
                    wide, left = (14, 9) if 'l2' in p else (19 if p[-2:] == '_l' else 15, 7)      # the R's light part reaches further than its dark one
                    box, more = (box[0] + left, box[1], box[0] + left + wide, box[3]), (more[0], (more[1][0], more[1][1], more[1][0] + wide, more[1][3]), *more[2:])
                if isinstance(more[0], str):
                    uv = at.cut(more[0], more[1])
                elif 'icon' not in p:
                    continue
                flags, add, colours = more[2] >> 8 & 15, more[2] & 255 == 2, [rgba(more[4][:8])] * 4
                if p == 'targetsite':                        # the program's tint, measured on the PC build's screen
                    colours, uv = [rgba('cf8b63ff')] * 4, (uv[0] + 1, uv[1] + 1, uv[2] - 1, uv[3] - 1)
                if d in ('I02-02', 'I01', 'I01-01', 'R03-02', 'SG cursor') and 'gradation' in p:      # darkens the ends of a row, as on the buttons of Create Profile
                    colours = [0xFF000000] * 4
                if create or d[:3] in ('I06', 'R00', 'R01', 'R04', 'T01', 'F23') or d[:5] == 'R03-0':  # so that the neighbours do not shine in: there the pictures stand against black
                    uv = (uv[0] + .5, uv[1] + .5, uv[2] - .5, uv[3] - .5)
                    if 'gradation' in p:                     # darkens the ends of a button
                        colours = [0xFF000000] * 4
                if d == 'R01-00' and more[3][-2:] == '26':   # the bars: MenuColorTableParam 0x26
                    colours = [rgba('14323cff')] * 4
            else:
                raw = bytes.fromhex(more.replace(' ', ''))
                if kind == 'MonoRect':
                    if p[:8] == 'blackout':                  # as dark as on the PC build's screen
                        raw = raw[:8] + bytes.fromhex('141414b4') + raw[12:]
                    colours, add = [rgba(raw[8:12])] * 4, (create or d[:3] in ('I06', 'T01') or d[:6] in ('R03-00', 'R03-01')) and raw[0] == 2
                    if d[:3] == 'R01':                       # MenuColorTableParam 0x2a and 0x2b: the grounds of the values, the lines
                        colours = [rgba({0x2a: '000000b4', 0x2b: '282421ff'}.get(raw[7], raw[8:12]))] * 4
                        if box[3] - box[1] == 1:
                            box = (*box[:3], box[1] + 1.4)
                elif kind == 'GouraudRect':
                    if box[3] - box[1] == 1:                 # a line would fall between the Vita's
                        box = (*box[:3], box[1] + 1.4)
                    colours = [rgba(raw[4 + 4 * i:8 + 4 * i]) for i in (0, 1, 3, 2)]
                elif kind == 'Text':
                    colours = [rgba(raw[8:12] if raw[8:12] != b'\xff' * 4 or d[:3] != 'F20' else 'cab99cff')] * 4     # the program tints the white ones
                    space, font, align = raw[3], raw[13], raw[14] << 4 | raw[15]
                    if d in ALIAS and p == 'text_param_caption' and d[0] in 'GE':      # what is told begins right under the name
                        align &= 0x30
                    if create and raw[7] == 3:                          # another of the program's tints, as measured: numbers in gold
                        colours = [rgba('9f8b55ff')] * 4
                    elif (d[:2] in ('R0', 'I0') or d in ALIAS) and raw[7] in (1, 3):      # MenuColorTableParam 1: names; 3: values. Measured on every page of the menu
                        colours = [rgba({1: 'c8aa8cff', 3: 'a08c55ff'}[raw[7]])] * 4
                    elif d[:3] in ('T03', 'I06') and raw[8:12] == b'\xff' * 4:     # MenuColorTableParam 1
                        colours = [rgba('c8aa8cff')] * 4
                else:
                    print('left out:', d, p, kind)
                    continue
            words_of = int.from_bytes(raw[26:28], 'big') if kind == 'Text' and d in OWN_WORDS else 0     # the menu's words it shows by itself
            for box, uv, flags in [(box, uv, flags)] if not whole else [(box, uv, flags | ONLY_VITA), (*whole, flags | ONLY_TV)]:
                pieces += struct.pack('<24s6BH4f4f4I', p.encode()[:23], kind == 'Text', flags, add, font, align, space, words_of, *box, *uv, *colours)
                n += 1
        dialogs += struct.pack('<20s2I', d.encode(), first, n - first)

    words = {}

    def say(kind, i, s):
        def tag(m, tv=False):
            names = CREATE_BUTTONS if create else BUTTONS
            if tv and m[1] in TV_BUTTONS:
                return TV_BUTTONS[m[1]]
            if m[1] not in names:
                print('no button for', m[1])
            if kind == BLOOD and m[1] == 'viewChange' and not tv:       # in the game it takes the weapon in both hands, in the menus it changes what they show
                return '㊧'
            return names.get(m[1], '')
        words[kind << 28 | i] = re.sub(r'<\?(\w+)\?>', tag, s)
        tv = re.sub(r'<\?(\w+)\?>', lambda m: tag(m, True), s)
        if tv != words[kind << 28 | i]:
            words[TV | kind << 28 | i] = tv
    things = []
    if title or what == 'ui':                                # the Profile List; a class's soul level as 330 + the class
        for i in (30901, 31001, 31002):
            say(MENU, i, tables['メニューその他'][i])
        for i in (41000, 41001, 41002):
            say(MENU, 100000 + i, tables['一行ヘルプ'][i])
            say(MENU, 200000 + i, tables['キーガイド'][i])
        for i in (1, 2, 41000, 41100, 45400):
            say(DIALOG, i, tables['ダイアログ'][i])
        say(NPC, 200800, tables['テキスト表示用タグ一覧'][200800])     # where they are: the demo has the one area
        who = load_bnd('GAMEPARAM/gameparamna.parambnd')['CharaInitParam'][1]
        for k, c in enumerate(CLASSES):
            say(MENU, 330 + k, str(sum(who[c]['base' + n] for n in ('Vit', 'Wil', 'End', 'Str', 'Dex', 'Mag', 'Fai', 'Luc')) - 80))
    if title:
        for i in (30000, 30001, 30002, 30101):
            say(MENU, i, tables['メニューその他'][i])
    elif create:
        for i in (30902, 32000, 32001, 32002, 32003, 32004, 32110, 32111, 32200):
            say(MENU, i, tables['メニューその他'][i])
        for i in (*range(1001, 1009), 1107):
            say(MENU, i, tables['メニュー共通テキスト'][i])
        for i in (1, 2, 42000, 42001):
            say(DIALOG, i, tables['ダイアログ'][i])
        for i in range(42000, 42005):
            say(MENU, i, tables['一行ヘルプ'][i])
            say(MENU, i + 1000, tables['キーガイド'][i])
        # Edit Appearance: names, the two ends of each slider (its number + 1 and + 2), hairstyles
        for i, s in tables['メニューその他'].items():
            if s and (i in (30903,) or 35000 <= i < 37700):
                say(MENU, i, s)
        for i, s in items['防具名'].items():
            if s and 500000 <= i < 502000:
                say(MENU, i, s)
        for i in tables['一行ヘルプ']:
            if 43000 <= i < 44000 and tables['一行ヘルプ'][i]:
                say(MENU, i + 10000, tables['一行ヘルプ'][i])
                say(MENU, i + 20000, tables['キーガイド'][i])
        say(DIALOG, 43001, tables['ダイアログ'][43001])
        who = load_bnd('GAMEPARAM/gameparamna.parambnd')['CharaInitParam'][1]
        for k, c in enumerate(CLASSES):                      # its name; its numbers in the screen's order
            say(MENU, 1 + k, tables['テキスト表示用タグ一覧'][CLASS_NAMES[k]])
            base = [who[c]['base' + n] for n in ('Vit', 'Wil', 'End', 'Str', 'Dex', 'Mag', 'Fai', 'Luc')]
            say(MENU, 11 + k, ' '.join(map(str, (*base, sum(base) - 80))))      # the last: the soul level, true for all ten
    elif film:
        for i in range(100, 131):
            say(FILM, i, tables['ムービー字幕'][i].rstrip())
        for i in range(32501300, 32501303):              # the scene after it
            say(FILM, i, tables['会話'][i].rstrip())
    else:
        things = others(say, tables, items, at)

    ccm = read(os.path.join(GAME, 'FONT', 'NA_ENGLISH', 'talkfont24.ccm' if film else 'dsfont24.ccm'))
    nrange, _, first, start = struct.unpack_from('>2H2I', ccm, 16)
    glyph = {}
    for k in range(nrange):
        a, b, g = struct.unpack_from('>3I', ccm, first + 12 * k)
        for c in range(a, b + 1):
            glyph[c] = struct.unpack_from('>4f4h', ccm, start + 24 * (g + c - a))
    used = set(range(32, 127)) | ({ord('③')} if not film else set()) | {ord(c) for s in words.values() for c in s if c != '\n'}
    glyphs = bytearray()
    for c in sorted(used):
        if chr(c) in 'ⓁⓇ':
            box, (pre, w, adv) = {'Ⓛ': (79, 404, 98, 423), 'Ⓡ': (102, 404, 121, 423)}[chr(c)], (1, 22, 24)
            uv = at.cut('Menu08', box)
        elif c in glyph:
            *uv, pre, w, adv, tex = glyph[c]
            uv = at.cut('TalkFont24_0000' if film else 'DSFont24_0001' if tex else 'DSFont24_1000', [round(v * 512) for v in uv])
        else:
            print('no letter', hex(c))
            continue
        glyphs += struct.pack('<H3bB2x4f', c, pre, w, adv, 22 if chr(c) in 'ⓁⓇ' else 26, *uv)
    table, blob = bytearray(), bytearray()
    for k in sorted(words):
        table += struct.pack('<2I', k, len(blob))
        blob += words[k].encode('utf-8') + b'\0'
    blob += b'\0' * (-len(blob) % 4)
    h = next(x for x in (256, 512, 1024, 2048, 4096) if x >= (at.y + at.shelf) * 4)
    data = at.rows[:h // 4].tobytes()
    out = os.path.join(REPO, 'port', 'demake', 'data', what + '.dui')
    with open(out, 'wb') as f:
        f.write(struct.pack('<4s9I', b'DUI1', WIDTH, h, len(glyphs) // 24, len(pieces) // 80, len(dialogs) // 28, len(table) // 8, len(blob), len(things), len(data)))
        f.write(glyphs + pieces + dialogs + table + blob + b''.join(struct.pack('<3i4f', *t) for t in things) + data)
    print('%s: %d x %d (%d rows used), %d letters, %d pieces, %d texts, %d items, %.2f MB' % (out, WIDTH, h, (at.y + at.shelf) * 4, len(glyphs) // 24, len(pieces) // 80, len(words), len(things), os.path.getsize(out) / 1048576))


if __name__ == '__main__':
    main()
    main('title')
    main('create')
    main('opening')
