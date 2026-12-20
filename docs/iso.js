// Reads the file table of a disc image (ISO 9660, with Joliet names if it has them). Files come out as slices of the image: nothing is copied.
const SECTOR = 2048;
const bytes = async (blob, at, n) => new DataView(await blob.slice(at, at + n).arrayBuffer());

/** image -> Map of 'PATH/IN/CAPITALS' -> Blob, for the paths enter(folder) and want(file) say yes to. null: not a disc image */
export async function readIso(image, enter, want) {
  let root, joliet = false;
  for (let s = 16; s < 64; s++) {                            // volume descriptors
    const d = await bytes(image, s * SECTOR, SECTOR);
    if (d.byteLength < SECTOR || d.getUint32(1) !== 0x43443030 || d.getUint8(5) !== 0x31) break;      // CD001
    const kind = d.getUint8(0);
    if (kind === 255) break;
    const wide = kind === 2 && d.getUint8(88) === 0x25 && d.getUint8(89) === 0x2f;
    if (kind === 1 && !root || wide) { root = { at: d.getUint32(158, true), size: d.getUint32(166, true) }; joliet = wide; }
  }
  if (!root) return null;
  const found = new Map(), text = new TextDecoder(joliet ? 'utf-16be' : 'latin1');

  const folder = async (dir, path) => {
    const d = await bytes(image, dir.at * SECTOR, dir.size);
    let parts = [];                                          // a file of 4 GB or more lies in several
    for (let o = 0; o + 33 < d.byteLength;) {
      const size = d.getUint8(o);
      if (!size) { o = (Math.floor(o / SECTOR) + 1) * SECTOR; continue; }        // no entry crosses a sector
      const at = d.getUint32(o + 2, true), length = d.getUint32(o + 10, true), flags = d.getUint8(o + 25), n = d.getUint8(o + 32);
      const name = text.decode(new Uint8Array(d.buffer, o + 33, n)).replace(/;\d+$/, '').replace(/\.$/, '').toUpperCase(), p = path + name;
      const dots = n === 1 && d.getUint8(o + 33) < 2;        // itself and the one above
      o += size;
      if (dots) continue;
      if (flags & 2) { if (enter(p)) await folder({ at, size: length }, p + '/'); continue; }
      parts.push(image.slice(at * SECTOR, at * SECTOR + length));
      if (flags & 0x80) continue;
      if (want(p)) found.set(p, parts.length > 1 ? new Blob(parts) : parts[0]);
      parts = [];
    }
  };
  await folder(root, '');
  return found;
}
