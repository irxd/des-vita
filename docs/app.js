// The page: finds the disc's files, hands the jobs to workers and saves what they make.
import { FFMPEG } from './sources.js';
import { findGame, findInImage, fromHandle } from './find.js';
import { makeZip, crc32 } from './zip.js';

const $ = (id) => document.getElementById(id);
const OUT = 'data/desvita_demo/', PIECE = 300;                    // pictures of a film one worker encodes at a time: ten seconds
const toFolder = 'showDirectoryPicker' in window;
let plan, disc, busy = false;

const mb = (n) => `${Math.round(n / 1048576)} MB`;
const fail = (text) => { $('error').textContent = text; $('error-card').hidden = !text; };
const say = (title, sub) => { $('status').textContent = title; $('detail').textContent = sub; };
const bar = (f) => { $('bar').hidden = false; $('bar').firstElementChild.style.width = `${(f * 100).toFixed(1)}%`; };

// the two rows the game can come from
const ROWS = ['pick-iso', 'pick'], small = (id) => $(id).querySelector('small'), NOTES = ROWS.map((id) => small(id).textContent);
function row(id, kind, text) {                               // one is in use, the other goes back to how it was
  ROWS.forEach((r, i) => { $(r).classList.remove('ok', 'bad'); small(r).textContent = NOTES[i]; });
  if (kind) $(id).classList.add(kind);
  if (text) small(id).textContent = text;
}

// ---- the disc ----
const WHY = {                                                // what is wrong with an ISO, and what to do
  packed: 'This is a zip, rar or 7z file, not an ISO. Unpack it first, then choose the ISO that was in it.',
  unreadable: 'The browser could not read it. If it is on a network or cloud drive, copy it to this computer first. If another program has it open, close that.',
  'no image': 'This file is not an ISO that this page can read. Open it on your computer (mount it, or unpack it), then choose the folder with PS3_GAME in it.',
  damaged: 'This ISO has a file table that this page cannot read. Open it on your computer (mount it, or unpack it), then choose the folder with PS3_GAME in it.',
  'cut off': 'This ISO is not complete: it ends before the files that should be in it. It may be a copy that stopped early, or only the first part of a split one.',
};
function nothing(r, what) {                                  // why the game was not found in an ISO or folder that could be read
  if (r.why) return WHY[r.why];
  if (r.other) return `This is not Demon’s Souls: ${what} has a PS3 game in it, but none of the files of this one.`;
  if (r.short) return 'The file names in it are cut short, so the page cannot tell the files apart. Unpack the ISO with another program, for example 7-Zip, then choose the folder with PS3_GAME in it.';
  const top = r.top.slice(0, 5).join(', ') + (r.top.length > 5 ? '…' : '');
  return `There is no PS3_GAME in ${what}. ` + (r.top.length ? `What is in it: ${top}.` : 'It is empty.');
}

function wanted() {
  const files = new Map(), folders = new Set();
  for (const n of Object.keys(plan.disc)) {
    files.set(n.toUpperCase(), n);
    const p = n.toUpperCase().split('/');
    for (let i = 1; i < p.length; i++) folders.add(p.slice(0, i).join('/'));
  }
  return { files, folders };
}

async function check(id, r) {
  const found = r.files ?? new Map(), names = Object.keys(plan.disc), missing = names.filter((n) => !found.has(n));
  disc = null;
  $('done').hidden = $('bar').hidden = true;
  row(id, 'bad', 'Not usable, see below');
  if (r.why || !r.game || r.short && missing.length) fail(nothing(r, id === 'pick' ? 'this folder' : 'this ISO'));
  else if (missing.length) fail(`${missing.length} files are missing, for example ${missing[0]}. The dump is not complete, or it is another version than the US one (BLUS30443).`);
  else if (await found.get('PARAM/GAMEPARAM/gameparamna.parambnd').slice(0, 4).text() !== 'BND3') {
    fail('The files are still encrypted. Decrypt the dump first, then choose the decrypted ISO or folder.');
  } else {
    fail('');
    disc = [...found].map(([name, data]) => ({ name, data }));
    const other = disc.filter((f) => f.data.size !== plan.disc[f.name]).length;
    row(id, 'ok', `All ${names.length} files found` + (other ? `, ${other} of another size than expected: the result may differ` : ''));
  }
  if (disc) say('Ready to convert', $('zip').checked ? 'Makes one zip of about 380 MB' : 'You’ll pick where to save about 380 MB');
  else say('Choose your game', 'The ISO or the folder');
  render();
}

async function pick() {
  if (!toFolder) return $('dir').click();
  let h;
  try { h = await window.showDirectoryPicker({ id: 'des-disc' }); } catch { return; }
  row('pick', '', 'Checking…');
  let r;
  try { r = await findGame(fromHandle(h), wanted()); } catch { r = { why: 'unreadable' }; }
  await check('pick', r);
}

async function image(file) {
  if (!file) return;
  row('pick-iso', '', 'Checking…');
  await check('pick-iso', await findInImage(file, wanted()));
}

async function listed(list) {                                // browsers that hand over a list of all files
  const root = { name: '', kids: new Map() };
  for (const f of list) {
    const p = f.webkitRelativePath.split('/').slice(1), name = p.pop();
    let at = root;
    for (const n of p) { if (!at.kids.has(n)) at.kids.set(n, { name: n, kids: new Map() }); at = at.kids.get(n); }
    at.kids.set(name, { name, file: async () => f });
  }
  const tree = (x) => x.kids ? { name: x.name, list: async () => [...x.kids.values()].map(tree) } : x;
  let r;
  try { r = await findGame(tree(root), wanted()); } catch { r = { why: 'unreadable' }; }
  await check('pick', r);
}

// ---- the work ----
function jobs() {
  const list = Object.entries(plan.jobs).map(([job, j]) => ({ kind: 'python', job, steps: j.steps, weight: j.weight }));
  for (const [name, frames] of Object.entries(plan.films)) {
    const n = Math.ceil(frames / PIECE), film = { name, pieces: Array(n), counts: Array.from({ length: n }, (_, i) => Math.min(PIECE, frames - i * PIECE)), sound: null, left: n + 1 };
    for (let i = 0; i < n; i++) list.push({ kind: 'piece', name, film, at: i, first: i * PIECE, count: i < n - 1 ? PIECE : 0, frames: Math.min(PIECE, frames - i * PIECE), weight: 45 });
    list.push({ kind: 'sound', name, film, weight: 8 });
  }
  return list.sort((a, b) => b.weight - a.weight);
}

function workers() {                                         // the whole browser: 5.8 GB at most with 6, 3.2 with 2; so 6 with 16 GB, 3 with 8 or when not told
  const asked = Number(new URLSearchParams(location.search).get('workers'));
  return asked || Math.max(1, Math.min(6, (navigator.hardwareConcurrency || 4) - 1, Math.floor((navigator.deviceMemory || 8) * 0.375)));
}

async function convert(save) {
  const todo = jobs(), total = todo.reduce((n, j) => n + j.weight, 0) + 4, began = performance.now();
  let spent = 0, made = 0, files = 0, stop;
  const names = new Set();                                   // each section's job makes the area's AI file
  const partly = new Map();                                  // what the workers have done of their present jobs
  const show = () => {
    const done = Math.min(1, [...partly.values()].reduce((n, x) => n + x, spent) / total);
    bar(done);
    const s = (performance.now() - began) / 1000, left = done > 0.08 ? s / done - s : 0;
    say(`Converting… ${Math.floor(done * 100)}%`, (left ? `About ${left < 90 ? Math.ceil(left / 10) * 10 + ' s' : Math.ceil(left / 60) + ' min'} left. ` : '') + 'Keep this tab open');
  };
  say('Loading the tools…', 'About 50 MB the first time');
  const r = await fetch(FFMPEG + 'ffmpeg-core.wasm');
  if (!r.ok) throw new Error('Could not load the tools. Check the internet connection and try again.');
  const ffmpeg = await WebAssembly.compile(await r.arrayBuffer());
  show();
  const keep = async (list) => { for (const f of list) if (!names.has(f.name)) { names.add(f.name); await save(f.name, f.data); files++; made += f.data.length; } };

  const run = (w, job) => new Promise((ok, no) => {
    w.onmessage = ({ data: m }) => { if (m.done) ok(m.out); else if (m.part) { partly.set(w, m.part * job.weight); show(); } else if (m.failed) no(new Error(`${job.job ?? job.name}: ${m.why}`)); };
    w.onerror = (e) => no(new Error(e.message || 'A worker stopped: the browser may be out of memory. Close other tabs and try again.'));
    const { film, weight, ...rest } = job;
    w.postMessage({ id: 1, ...rest });
  });
  const start = () => {
    const w = new Worker('worker.js', { type: 'module' });
    w.postMessage({ files: disc, ffmpeg, film: plan.film });
    return w;
  };
  const all = new Set();
  const loop = async () => {
    const w = start();
    all.add(w);
    try {
      while (todo.length && !stop) {
        const job = todo.shift(), out = await run(w, job);
        if (stop) return;
        if (job.kind === 'python') await keep(out);
        else {
          const f = job.film;
          if (job.kind === 'sound') f.sound = out[0].data; else f.pieces[job.at] = out[0].data;
          if (!--f.left) await keep(await run(w, { kind: 'join', name: f.name, pieces: f.pieces, counts: f.counts, sound: f.sound }));
        }
        spent += job.weight;
        partly.delete(w);
        show();
      }
    } catch (e) { stop ??= e; throw e; } finally { w.terminate(); all.delete(w); }
  };
  try { await Promise.all(Array.from({ length: workers() }, loop)); } finally { for (const w of all) w.terminate(); }
  console.info(`converted in ${((performance.now() - began) / 1000).toFixed(0)} s with ${workers()} workers: ${files} files, ${made} bytes`);
  return { files, made };
}

// ---- saving ----
async function folderSaver() {
  const root = await window.showDirectoryPicker({ id: 'des-out', mode: 'readwrite' });
  let dir = root;
  for (const p of OUT.split('/').filter(Boolean)) dir = await dir.getDirectoryHandle(p, { create: true });
  const save = async (name, data) => {
    const w = await (await dir.getFileHandle(name, { create: true })).createWritable();
    await w.write(data);
    await w.close();
  };
  return { save, end: () => `Saved into “${root.name}”` };
}

function zipSaver() {
  const entries = [];
  const save = async (name, data) => { entries.push({ path: OUT + name, parts: [new Blob([data])], size: data.length, crc: crc32(0, data) }); };
  const end = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(makeZip(entries));
    a.download = 'desvita_demo-data.zip';
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 600_000);
    return 'Your browser is saving the zip';
  };
  return { save, end };
}

async function go() {
  fail('');
  $('done').hidden = true;
  const zip = $('zip').checked;
  let saver, lock;
  try { saver = zip ? zipSaver() : await folderSaver(); } catch (e) { if (e.name !== 'AbortError') fail(`Cannot write there: ${e.message}`); return; }
  busy = true; render();
  try { lock = await navigator.wakeLock?.request('screen'); } catch { /* only a nicety */ }
  try {
    const { files, made } = await convert(saver.save);
    bar(1);
    say('Done', `${saver.end()}: ${files} files, ${mb(made)}`);
    $('unzip').hidden = !zip;
    $('done').hidden = false;
  } catch (e) {
    console.error(e);
    $('bar').hidden = true;
    say('Converting failed', 'See the message above');
    fail(`Something went wrong. ${e.message}`);
  }
  lock?.release();
  busy = false; render();
}

function render() {
  $('go').disabled = !disc || busy;
  $('pick').disabled = $('pick-iso').disabled = busy || !plan;
  $('zip').disabled = busy || !toFolder;
  $('zip-note').textContent = !toFolder ? 'Saving to a folder needs Chrome or Edge' : $('zip').checked ? 'On: one zip to unzip yourself' : 'Off: save straight into a folder you pick';
}

window.addEventListener('beforeunload', (e) => { if (busy) e.preventDefault(); });
$('pick').onclick = pick;
$('dir').onchange = (e) => listed(e.target.files);
$('pick-iso').onclick = () => $('iso').click();
$('iso').onchange = async (e) => { await image(e.target.files[0]); e.target.value = ''; };
$('go').onclick = go;
$('zip').onchange = () => { if (disc && $('done').hidden) say('Ready to convert', $('zip').checked ? 'Makes one zip of about 380 MB' : 'You’ll pick where to save about 380 MB'); render(); };
if (!toFolder) $('zip').checked = true;
render();
try { plan = await (await fetch('plan.json', { cache: 'no-cache' })).json(); } catch { fail('Could not load the page completely. Reload it to try again.'); }
render();
