// Finds the game in what was chosen: a disc image or a folder. Both are trees: a folder is { name, list() }, a file { name, file() }.
import { openImage, CutOff } from './iso.js';

const DEEPER = 2, MANY = 300;                                // folders below the chosen one to look in, and how many at most

/** a folder of the file system as such a tree */
export const fromHandle = (h) => h.kind === 'file' ? { name: h.name, file: () => h.getFile() } : { name: h.name, list: async () => {
  const out = [];
  for await (const x of h.values()) out.push(fromHandle(x));
  return out;
} };

const folders = (list) => list.filter((x) => x.list), named = (list, name) => folders(list).find((x) => x.name.toUpperCase() === name);

async function usrdir(root) {                                // the root itself, or USRDIR somewhere below it
  let level = [root], seen = 0, top = [];
  for (let deep = 0; deep <= DEEPER; deep++) {
    const next = [];
    for (const at of level) {
      if (seen++ > MANY) break;
      let list;
      try { list = await at.list(); } catch (e) {
        if (deep && ['NotAllowedError', 'NotFoundError'].includes(e.name)) continue;         // a folder the browser may not open
        throw e;
      }
      if (!deep) top = list.map((x) => x.name);
      if (named(list, 'PARAMDEF')) return { at, top };
      let usr = named(list, 'USRDIR');
      const game = named(list, 'PS3_GAME');
      if (!usr && game) usr = named(await game.list(), 'USRDIR');
      if (usr && named(await usr.list(), 'PARAMDEF')) return { at: usr, top };
      if (usr || game) return { at: null, top, other: true };                                // a disc, but not of this game
      next.push(...folders(list));
    }
    level = next;
  }
  return { at: null, top };
}

/** tree -> { files: Map of our name -> Blob, top: names in the root, game: found, other: a disc of something else, short: names cut to 8.3 } */
export async function findGame(root, want) {
  const { at, top, other } = await usrdir(root), files = new Map();
  let long = false;
  const walk = async (dir, path) => {                        // only into folders that hold something we need
    for (const x of await dir.list()) {
      const p = path + x.name.toUpperCase();
      if (/\.[^.]{4,}$/.test(p)) long = true;
      if (x.list) { if (want.folders.has(p)) await walk(x, p + '/'); }
      else if (want.files.has(p)) files.set(want.files.get(p), await x.file());
    }
  };
  if (at) await walk(at, '');
  return { files, top, other, game: !!at, short: !!at && !long };
}

/** disc image -> the same, from the names in it that find the most; or { why } it cannot be read */
export async function findInImage(image, want) {
  try {
    const head = new Uint8Array(await image.slice(0, 4).arrayBuffer()), magic = String.fromCharCode(...head);
    if (/^(PK\x03\x04|Rar!|7z\xbc\xaf)/.test(magic)) return { why: 'packed' };
    let best, broken;
    for (const tree of await openImage(image)) {
      let r;
      try { r = await findGame(tree, want); } catch (e) {
        if (e instanceof DOMException) throw e;
        broken = e; continue;
      }
      if (!best || r.files.size > best.files.size) best = r;
      if (best.files.size === want.files.size) break;
    }
    if (broken && (!best || broken instanceof CutOff && best.files.size < want.files.size)) throw broken;
    return best ?? { why: 'no image' };
  } catch (e) {
    return { why: e instanceof DOMException ? 'unreadable' : e instanceof CutOff ? 'cut off' : 'damaged' };
  }
}
