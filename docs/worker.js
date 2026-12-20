// One worker: runs converters (Python, through Pyodide) and film pieces (ffmpeg). Each half is loaded when first needed.
import { PYODIDE, FFMPEG } from './sources.js';

let files, ffmpegModule, py, core, film = {};
const post = (m, t) => self.postMessage(m, t);

self.onmessage = async ({ data: m }) => {
  if (m.files) { files = m.files; ffmpegModule = m.ffmpeg; film = m.film; return; }
  try {
    const out = m.kind === 'python' ? await convert(m) : m.kind === 'sound' ? await sound(m) : m.kind === 'piece' ? await piece(m) : await join(m);
    post({ done: m.id, out }, out.map((f) => f.data.buffer));
  } catch (e) {
    post({ failed: m.id, why: String(e?.message ?? e).trim().split('\n').slice(-3).join(' ') });
  }
};

// ---- ffmpeg ----
async function ffmpeg() {
  if (core) return core;
  const { default: make } = await import(FFMPEG + 'ffmpeg-core.js');
  core = await make({
    locateFile: (f) => FFMPEG + f,
    instantiateWasm: (info, ready) => { WebAssembly.instantiate(ffmpegModule, info).then((i) => ready(i)); return {}; },
  });
  return core;
}

let said = [];
function exec(args, frames) {
  said = [];
  let last = 0;
  core.setLogger(({ message }) => {
    const m = frames && /^frame=\s*(\d+)/.exec(message);
    if (m) { if (m[1] - last > 20) { last = +m[1]; post({ part: Math.min(1, last / frames) }); } return; }
    said.push(message); if (said.length > 20) said.shift();
  });
  core.setTimeout(-1);
  const r = core.exec('-v', 'error', ...(frames ? ['-stats'] : []), '-y', ...args);
  core.reset();
  if (r) throw new Error('ffmpeg: ' + (said.at(-1) ?? r));
}
const take = (name) => { const d = core.FS.readFile(name); core.FS.unlink(name); return d; };

// what the converters call with subprocess.run(['ffmpeg', ... '-i', '-', ... '-'], input=...)
self.pipe = (args, input) => {
  const a = [...args];
  core.FS.writeFile('in', input);
  a[a.indexOf('-i') + 1] = 'in';
  a[a.length - 1] = 'out';
  exec(a);
  core.FS.unlink('in');
  return take('out');
};

// ---- films: 2048 bytes of header, then an MPEG program stream with MPEG-2 pictures and plain 16-bit sound ----
const FRAME = 1001 / 30000;

async function piece({ name, first, count, frames }) {               // count pictures from number first on, as H.264
  await ffmpeg();
  mountFilm(name);
  const lead = Math.min(first, 60);                          // begins early: the pictures before a cut are needed to decode those behind it
  const seek = first ? ['-ss', ((first - lead) * FRAME).toFixed(6)] : [];
  const cut = lead ? `trim=start=${((lead - 0.5) * FRAME).toFixed(6)},setpts=PTS-STARTPTS,` : '';
  exec([...seek, '-f', 'mpeg', '-i', '/film/film.mpg', '-map', '0:v', '-vf', `${cut}scale=${film.size}:flags=lanczos,setsar=1`, ...(count ? ['-frames:v', String(count)] : []),
    ...film.video.split(' '), 'piece.mp4'], frames);
  return [{ name: 'piece', data: take('piece.mp4') }];
}

function mountFilm(name) {
  const f = files.find((x) => x.name === `MOVIE/${name}.pam`).data;
  if (core.FS.analyzePath('/film').exists) core.FS.unmount('/film'); else core.FS.mkdir('/film');
  core.FS.mount(core.FS.filesystems.WORKERFS, { blobs: [{ name: 'film.mpg', data: f.slice(2048) }] }, '/film');
}

async function sound({ name }) {                             // the samples of private stream 0x40, four bytes into each packet
  await ffmpeg();
  const f = files.find((x) => x.name === `MOVIE/${name}.pam`).data, reader = new FileReaderSync(), STEP = 16 << 20, parts = [];
  let base = 2048, b = new Uint8Array(0), at = 0;
  const need = (n) => {                                      // n bytes from at on; false at the end
    if (at + n <= b.length) return true;
    base += at; at = 0;
    b = new Uint8Array(reader.readAsArrayBuffer(f.slice(base, base + STEP)));
    return n <= b.length;
  };
  while (need(14)) {
    if (b[at] || b[at + 1] || b[at + 2] !== 1) throw new Error(`${name}.pam is damaged near byte ${base + at}`);
    const kind = b[at + 3];
    if (kind === 0xb9) break;
    if (kind === 0xba) { at += 14 + (b[at + 13] & 7); continue; }
    const size = 6 + (b[at + 4] << 8 | b[at + 5]);
    if (kind === 0xbd) {
      if (!need(size)) break;
      parts.push(b.slice(at + 9 + b[at + 8] + 4, at + size));
    }
    at += size;
  }
  core.FS.writeFile('sound.pcm', new Uint8Array(await new Blob(parts).arrayBuffer()));
  exec(['-f', 's16be', '-ar', '48000', '-ac', '2', '-i', 'sound.pcm', ...film.audio.split(' '), 'sound.m4a']);
  core.FS.unlink('sound.pcm');
  return [{ name: 'sound', data: take('sound.m4a') }];
}

async function join({ name, pieces, counts, sound: tune }) {
  await ffmpeg();
  pieces.forEach((d, i) => core.FS.writeFile(`p${i}.mp4`, d));
  core.FS.writeFile('list', pieces.map((_, i) => `file p${i}.mp4\nduration ${(counts[i] * FRAME).toFixed(6)}\n`).join(''));
  core.FS.writeFile('sound.m4a', tune);
  exec(['-f', 'concat', '-safe', '0', '-i', 'list', '-i', 'sound.m4a', '-map', '0:v', '-map', '1:a', '-c', 'copy', '-movflags', '+faststart', 'film.mp4']);
  pieces.forEach((_, i) => core.FS.unlink(`p${i}.mp4`));
  return [{ name: name + '.mp4', data: take('film.mp4') }];
}

// ---- the converters ----
const ROOT = '/w', DATA = ROOT + '/port/demake/data';

async function python() {
  if (py) return py;
  const { loadPyodide } = await import(PYODIDE + 'pyodide.mjs');
  py = await loadPyodide({ indexURL: PYODIDE, stdout() {}, stderr() {} });
  await py.loadPackage(['numpy', 'pillow', 'lz4'], { messageCallback() {} });
  const list = await (await fetch('converter/list.json', { cache: 'no-cache' })).json();
  py.FS.mkdirTree(ROOT + '/tools/demake');
  py.FS.mkdirTree(ROOT + '/port/des-recomp/tools');
  for (const n of list) {
    const r = await fetch('converter/' + n, { cache: 'no-cache' });
    if (!r.ok) throw new Error(`could not load ${n}`);
    py.FS.writeFile(`${ROOT}/${n === 'souls_formats.py' ? 'port/des-recomp/tools' : 'tools/demake'}/${n}`, await r.text());
  }
  const disc = ROOT + '/port/des-recomp/game/PS3_GAME/USRDIR';
  py.FS.mkdirTree(disc);
  py.FS.mount(py.FS.filesystems.WORKERFS, { blobs: files.filter((f) => !f.name.startsWith('MOVIE/')) }, disc);
  py.runPython(`
import sys, types, subprocess, js
from pyodide.ffi import to_js
sys.path.insert(0, '${ROOT}/tools/demake')
subprocess.run = lambda a, input=None, **k: types.SimpleNamespace(stdout=js.pipe(to_js(a[1:]), to_js(input)).to_bytes())
import jobs`);
  return py;
}

async function convert({ job, steps }) {
  if (steps.some(([m, what]) => m === 'convert_snd' && what !== 'title')) await ffmpeg();     // music
  await python();
  py.FS.mkdirTree(DATA);
  try {
    let n = 0;
    self.step = () => post({ part: ++n / (steps.length + 1) });
    py.runPython(`jobs.run('${job}', js.step); jobs.finish('${DATA}')`);
    const out = py.FS.readdir(DATA).filter((n) => n[0] !== '.').map((name) => ({ name, data: py.FS.readFile(`${DATA}/${name}`) }));
    return out;
  } finally {
    for (const n of py.FS.readdir(DATA)) if (n[0] !== '.') py.FS.unlink(`${DATA}/${n}`);
  }
}
