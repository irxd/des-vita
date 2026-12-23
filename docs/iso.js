// Reads the file tables of a disc image: ISO 9660, its Joliet names, and UDF. Files come out as slices of the image: nothing is copied.
const SECTOR = 2048;

export class CutOff extends Error {}                         // the image ends before something it should have
const bytes = async (blob, at, n) => {
  if (at + n > blob.size) throw new CutOff();
  return new DataView(await blob.slice(at, at + n).arrayBuffer());
};
const joined = (parts) => parts.length === 1 ? parts[0] : new Blob(parts);

/** image -> the trees of names in it, best first: [] when it is not a disc image. A folder is { name, list() }, a file { name, file() } */
export async function openImage(image) {
  const trees = [];
  let cut;
  for (const open of [iso9660, udf]) {
    try { trees.push(...await open(image)); } catch (e) {
      if (e instanceof DOMException) throw e;                // the browser cannot read the file at all
      if (e instanceof CutOff) cut = e;                      // anything else: that part is damaged, the other may do
    }
  }
  if (!trees.length && cut) throw cut;
  return trees;
}

// ---- ISO 9660 and Joliet ----
async function iso9660(image) {
  let plain, joliet;
  for (let s = 16; s < 64 && (s + 1) * SECTOR <= image.size; s++) {              // volume descriptors
    const d = await bytes(image, s * SECTOR, SECTOR);
    if (d.getUint32(1) !== 0x43443030 || d.getUint8(5) !== 0x31) break;          // CD001
    const kind = d.getUint8(0);
    if (kind === 255) break;
    const root = { at: d.getUint32(158, true), size: d.getUint32(166, true) };
    if (kind === 1) plain ??= root;
    if (kind === 2 && d.getUint8(88) === 0x25 && d.getUint8(89) === 0x2f) joliet = root;
  }
  const tree = (root, code) => {
    const text = new TextDecoder(code);
    const folder = (name, at, size) => ({ name, list: async () => {
      const d = await bytes(image, at * SECTOR, size), out = [];
      let parts = [];                                        // a file of 4 GB or more lies in several
      for (let o = 0; o + 33 < d.byteLength;) {
        const step = d.getUint8(o);
        if (!step) { o = (Math.floor(o / SECTOR) + 1) * SECTOR; continue; }      // no entry crosses a sector
        const start = d.getUint32(o + 2, true), length = d.getUint32(o + 10, true), flags = d.getUint8(o + 25), n = d.getUint8(o + 32);
        const x = text.decode(new Uint8Array(d.buffer, o + 33, n)).replace(/;\d+$/, '').replace(/\.$/, '');
        const dots = n === 1 && d.getUint8(o + 33) < 2;      // itself and the one above
        o += step;
        if (dots) continue;
        if (flags & 2) { out.push(folder(x, start, length)); continue; }
        parts.push([start * SECTOR, length]);
        if (flags & 0x80) continue;
        const all = parts;
        out.push({ name: x, file: async () => joined(all.map(([a, l]) => slice(image, a, l))) });
        parts = [];
      }
      return out;
    } });
    return folder('', root.at, root.size);
  };
  return [joliet && tree(joliet, 'utf-16be'), plain && tree(plain, 'latin1')].filter(Boolean);
}

function slice(image, at, n) {
  if (at + n > image.size) throw new CutOff();
  return image.slice(at, at + n);
}

// ---- UDF (ECMA-167), with the metadata partition of 2.50 and later ----
async function udf(image) {
  const last = Math.floor(image.size / SECTOR) - 1;
  let anchor;
  for (const s of [256, last, last - 256, 512]) {
    if (s < 0 || s > last) continue;
    const d = await bytes(image, s * SECTOR, 512);
    if (d.getUint16(0, true) === 2 && d.getUint32(12, true) === s) { anchor = d; break; }
  }
  if (!anchor) return [];

  const starts = new Map();                                  // partition number -> its first sector
  let volume;
  const from = anchor.getUint32(20, true), count = anchor.getUint32(16, true) / SECTOR;
  for (let s = from; s < from + count; s++) {
    const d = await bytes(image, s * SECTOR, SECTOR), tag = d.getUint16(0, true);
    if (tag === 5) starts.set(d.getUint16(22, true), d.getUint32(188, true));
    if (tag === 6) volume = d;
    if (tag === 8) break;
  }
  if (!volume || volume.getUint32(212, true) !== SECTOR) return [];

  // a partition turns a run of its blocks into runs of the image: [start, length] in bytes
  const parts = [];
  for (let i = 0, o = 440; i < volume.getUint32(268, true); i++, o += volume.getUint8(o + 1)) {
    const kind = volume.getUint8(o), ident = kind === 2 ? new TextDecoder('latin1').decode(new Uint8Array(volume.buffer, o + 5, 23)) : '';
    const start = starts.get(volume.getUint16(o + (kind === 2 ? 38 : 4), true));
    const plain = (block, n) => [[(start + block) * SECTOR, n]];
    if (start === undefined || ident.startsWith('*UDF Virtual')) parts.push(null);
    else if (!ident.startsWith('*UDF Metadata')) parts.push(plain);
    else {
      let runs;
      for (const at of [volume.getUint32(o + 40, true), volume.getUint32(o + 44, true)]) {       // the file of all tables, and its mirror
        try { runs = (await entry(plain, at)).runs; break; } catch (e) { if (e instanceof DOMException) throw e; }
      }
      parts.push(runs && ((block, n) => {
        const out = [];
        let at = block * SECTOR;
        for (const [a, l] of runs) {
          if (n > 0 && at < l) { const k = Math.min(n, l - at); out.push([a + at, k]); at += k; n -= k; }
          at -= l;
        }
        if (n > 0) throw new Error('outside the metadata');
        return out;
      }));
    }
  }

  async function entry(part, block) {                        // a file's or folder's entry -> where its content lies
    if (!part) throw new Error('no such partition');
    const at = part(block, SECTOR)[0][0], d = await bytes(image, at, SECTOR), tag = d.getUint16(0, true);
    if (tag !== 261 && tag !== 266) throw new Error('not a file entry');
    const h = tag === 261 ? 168 : 208, size = Number(d.getBigUint64(56, true)), how = d.getUint16(34, true) & 7;
    let o = h + 8 + d.getUint32(h, true), end = o + d.getUint32(h + 4, true), left = size;
    if (how === 3) return { size, runs: [[at + o, size]] };  // small ones lie in the entry itself
    if (how > 1) throw new Error('unknown kind of entry');
    const runs = [], step = how ? 16 : 8;
    let v = d;
    while (left > 0 && o + step <= end) {
      const word = v.getUint32(o, true), kind = word >>> 30, n = word & 0x3fffffff, start = v.getUint32(o + 4, true);
      const where = how ? parts[v.getUint16(o + 8, true)] : part;
      o += step;
      if (!n) break;
      if (!where) throw new Error('no such partition');
      if (kind === 3) {                                      // the list goes on in another block
        v = await bytes(image, where(start, SECTOR)[0][0], SECTOR);
        if (v.getUint16(0, true) !== 258) throw new Error('broken list');
        o = 24; end = o + v.getUint32(20, true);
        continue;
      }
      const k = Math.min(n, left);
      if (kind) runs.push([-1, k]); else runs.push(...where(start, k));          // -1: never written, reads as zeros
      left -= k;
    }
    if (left > 0) throw new Error('content missing');
    return { size, runs };
  }
  const content = async (part, block) => joined((await entry(part, block)).runs.map(([a, n]) => a < 0 ? new Blob([new Uint8Array(n)]) : slice(image, a, n)));

  const folder = (name, part, block) => ({ name, list: async () => {
    const blob = await content(part, block), d = await bytes(blob, 0, blob.size), out = [];
    for (let o = 0; o + 38 <= d.byteLength;) {
      if (d.getUint16(o, true) !== 257) throw new Error('broken folder');
      const flags = d.getUint8(o + 18), n = d.getUint8(o + 19), at = d.getUint32(o + 24, true), where = parts[d.getUint16(o + 28, true)], skip = d.getUint16(o + 36, true);
      const name = new Uint8Array(d.buffer, o + 38 + skip, n);
      o += (38 + skip + n + 3) & ~3;
      if (flags & 12 || !n) continue;                        // deleted, or the folder above
      const x = new TextDecoder(name[0] === 16 ? 'utf-16be' : 'latin1').decode(name.subarray(1));
      out.push(flags & 2 ? folder(x, where, at) : { name: x, file: () => content(where, at) });
    }
    return out;
  } });

  const set = parts[volume.getUint16(256, true)];
  if (!set) return [];
  const d = await bytes(image, set(volume.getUint32(252, true), SECTOR)[0][0], SECTOR);
  if (d.getUint16(0, true) !== 256) return [];
  return [folder('', parts[d.getUint16(408, true)], d.getUint32(404, true))];
}
