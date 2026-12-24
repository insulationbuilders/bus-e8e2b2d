// The real shape of every roof, from the public laser survey of the city (USGS 3DEP, on Amazon's open data): flat, or two or
// four slopes, and how high the eaves and the ridge are. Reads data/footprints.json, writes data/laser/roofs.json for build-map.py.
//   node build-roofs.mjs <folder with laz-perf.js and laz-perf.wasm>
import fs from 'node:fs';
import { createRequire } from 'node:module';
const LAZ = process.argv[2];
const D = new URL('./data/', import.meta.url).pathname;
fs.mkdirSync(D + 'laser/files', { recursive: true });
const EPT = 'https://s3-us-west-2.amazonaws.com/usgs-lidar-public/NY_NewYorkCity', EARTH = 2 * Math.PI * 6378137;
const merc = ([lng, lat]) => { const r = (lat * Math.PI) / 180; return [(lng / 360) * EARTH, (Math.log(Math.tan(r) + 1 / Math.cos(r)) / (2 * Math.PI)) * EARTH]; };
const K = Math.cos((40.61 * Math.PI) / 180);   // Web Mercator metres to real ones here
const FT = 0.3048, DEEP = 7;

const fp = JSON.parse(fs.readFileSync(D + 'footprints.json'));
const O = merc([-73.974147, 40.611454]);
const polys = fp.flatMap((f, i) => f.the_geom.coordinates.map((poly, k) => ({ id: `${i}/${k}`, g: Number(f.ground_elevation || 0) * FT, top: Number(f.height_roof || 12) * FT, a: [],
  ring: poly[0].slice(0, -1).map((p) => { const m = merc(p); return [(m[0] - O[0]) * K, (m[1] - O[1]) * K]; }) })));
const CELL = 12, grid = new Map(), key = (x, y) => (Math.floor(x / CELL) + 5000) * 10000 + Math.floor(y / CELL) + 5000;
for (const b of polys) {
  const xs = b.ring.map((p) => p[0]), ys = b.ring.map((p) => p[1]);
  for (let x = Math.floor(Math.min(...xs) / CELL); x <= Math.max(...xs) / CELL; x++) for (let y = Math.floor(Math.min(...ys) / CELL); y <= Math.max(...ys) / CELL; y++) {
    const k = (x + 5000) * 10000 + y + 5000; if (!grid.has(k)) grid.set(k, []); grid.get(k).push(b);
  }
}
const inside = (r, x, y) => { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++) { const a = r[i], b = r[j]; if ((a[1] > y) !== (b[1] > y) && x < ((b[0] - a[0]) * (y - a[1])) / (b[1] - a[1]) + a[0]) c = !c; } return c; };

const json = async (p) => (await fetch(`${EPT}/${p}`)).json();
const ept = await json('ept.json');
const [x0, y0] = merc([-73.9785, 40.5995]), [x1, y1] = merc([-73.8975, 40.62]), keys = [];
const touches = (k) => { const [d, x, y] = k.split('-').map(Number), s = (ept.bounds[3] - ept.bounds[0]) / 2 ** d, bx = ept.bounds[0] + x * s, by = ept.bounds[1] + y * s; return bx <= x1 && bx + s >= x0 && by <= y1 && by + s >= y0; };
const walk = async (file) => { const more = []; for (const [k, n] of Object.entries(await json(`ept-hierarchy/${file}.json`))) { if (!touches(k) || Number(k.split('-')[0]) > DEEP) continue; if (n === -1) { if (k !== file) more.push(k); } else if (n > 0) keys.push(k); } await Promise.all(more.map(walk)); };
await walk('0-0-0-0');
console.log('files', keys.length);
globalThis.window = globalThis; globalThis.document = { currentScript: { src: '' } };   // laz-perf's web build looks for a page
const LP = await createRequire(import.meta.url)(LAZ + '/laz-perf.js')({ locateFile: (f) => `${LAZ}/${f}`, wasmBinary: fs.readFileSync(LAZ + '/laz-perf.wasm') });
let n = 0;
const read = (bytes) => {
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), size = dv.getUint16(105, true);
  let count = dv.getUint32(107, true); if (!count) count = Number(dv.getBigUint64(247, true));
  const sc = [131, 139, 147].map((o) => dv.getFloat64(o, true)), of = [155, 163, 171].map((o) => dv.getFloat64(o, true));
  const f = LP._malloc(bytes.byteLength), q = LP._malloc(size), zip = new LP.LASZip();
  LP.HEAPU8.set(bytes, f); zip.open(f, bytes.byteLength);
  for (let i = 0; i < count; i++) {
    zip.getPoint(q);
    const H = LP.HEAP32 ?? new Int32Array(LP.HEAPU8.buffer), o = q >> 2;
    const x = (H[o] * sc[0] + of[0] - O[0]) * K, y = (H[o + 1] * sc[1] + of[1] - O[1]) * K, z = H[o + 2] * sc[2] + of[2];
    for (const b of grid.get(key(x, y)) || []) if (z > b.g + 1.8 && z < b.g + b.top + 3 && inside(b.ring, x, y)) { b.a.push(x, y, z - b.g); n++; break; }
  }
  zip.delete(); LP._free(q); LP._free(f);
};
let done = 0;
await Promise.all([...Array(8)].map(async () => {
  for (let k = keys.shift(); k; k = keys.shift()) {
    const file = `${D}laser/files/${k}.laz`;
    if (!fs.existsSync(file)) { const r = await fetch(`${EPT}/ept-data/${k}.laz`); if (!r.ok) throw new Error(`${k} ${r.status}`); fs.writeFileSync(file, Buffer.from(await r.arrayBuffer())); }
    read(new Uint8Array(fs.readFileSync(file)));
    if (++done % 30 === 0) console.log(done, n);
  }
}));

// one roof: lay the points on the building's own axes and see which shape explains their heights
const med = (v) => { const s = [...v].sort((a, b) => a - b); return s[s.length >> 1]; };
const line = (X, Y) => { let sx = 0, sy = 0, xx = 0, xy = 0, m = X.length; for (let i = 0; i < m; i++) { sx += X[i]; sy += Y[i]; xx += X[i] * X[i]; xy += X[i] * Y[i]; } const k = (m * xy - sx * sy) / (m * xx - sx * sx || 1), c = (sy - k * sx) / m; return { k, c }; };
const out = {}, tally = { flat: 0, gable: 0, hip: 0, none: 0 };
for (const b of polys) {
  const m = b.a.length / 3;
  if (m < 14) { tally.none++; continue; }
  // the axis: the direction of the walls, weighted by their length
  let c4 = 0, s4 = 0;
  b.ring.forEach((p, i) => { const q = b.ring[(i + 1) % b.ring.length], L = Math.hypot(q[0] - p[0], q[1] - p[1]), t = Math.atan2(q[1] - p[1], q[0] - p[0]) * 4; c4 += Math.cos(t) * L; s4 += Math.sin(t) * L; });
  let th = Math.atan2(s4, c4) / 4;
  const span = (t) => { const c = Math.cos(t), s = Math.sin(t), u = b.ring.map((p) => p[0] * c + p[1] * s), v = b.ring.map((p) => -p[0] * s + p[1] * c); return [Math.min(...u), Math.max(...u), Math.min(...v), Math.max(...v)]; };
  let S = span(th);
  if (S[1] - S[0] < S[3] - S[2]) { th += Math.PI / 2; S = span(th); }
  const c = Math.cos(th), s = Math.sin(th), U = (S[0] + S[1]) / 2, V = (S[2] + S[3]) / 2, A = (S[1] - S[0]) / 2, B = (S[3] - S[2]) / 2;   // half the length, half the width
  let P = []; for (let i = 0; i < m; i++) { const x = b.a[i * 3], y = b.a[i * 3 + 1]; P.push([x * c + y * s - U, -x * s + y * c - V, b.a[i * 3 + 2]]); }
  const h0 = med(P.map((p) => p[2])); P = P.filter((p) => Math.abs(p[2] - h0) < 4.5);
  const spread = (list) => med(list.map((d) => Math.abs(d)));
  const flat = spread(P.map((p) => p[2] - h0));
  const up = P.map((p) => p[2]).sort((a, b) => a - b), rise = up[Math.floor(up.length * 0.93)] - up[Math.floor(up.length * 0.2)];   // how much the roof rises
  let best = null;
  const shapes = B > 2.2 && B < 9 && A < 22 ? [['gable', (u, v) => Math.abs(v), B, 1], ['cross', (u) => Math.abs(u), A, 1], ['hip', (u, v) => Math.max(Math.abs(v), Math.abs(u) - (A - B)), B, 0.97]] : [];
  for (const [kind, f, w, bias] of shapes) {
    let Q = P, fit = null;
    for (let pass = 0; pass < 4; pass++) { fit = line(Q.map((p) => f(p[0], p[1])), Q.map((p) => p[2])); const e = Q.map((p) => Math.abs(p[2] - fit.c - fit.k * f(p[0], p[1]))), lim = Math.max(0.35, med(e) * 2.6); const R = Q.filter((_, i) => e[i] < lim); if (R.length < P.length * 0.5) break; Q = R; }
    const err = spread(P.map((p) => p[2] - fit.c - fit.k * f(p[0], p[1]))) * bias, drop = -fit.k * w;
    if (fit.k < -0.14 && fit.k > -1.6 && drop > 0.7 && (!best || err < best.err)) best = { kind, err, ridge: fit.c, k: -fit.k, drop, w };
  }
  if (best && best.err < 0.7 && (best.err < flat * 0.62 || (best.err < flat * 0.85 && rise > 1.5))) {   // the second: dormers and porches blur a real slope
    const kind = best.kind === 'hip' ? 'hip' : 'gable', ax = best.kind === 'cross' ? th + Math.PI / 2 : th;
    tally[kind]++;
    out[b.id] = { t: kind === 'hip' ? 2 : 1, h: +best.ridge.toFixed(2), k: +best.k.toFixed(3), x: +(U * c - V * s).toFixed(2), y: +(U * s + V * c).toFixed(2), a: +ax.toFixed(4), e: +(kind === 'hip' ? A - B : 0).toFixed(2) };
  } else { tally.flat++; out[b.id] = { t: 0, h: +h0.toFixed(2) }; }
}
fs.writeFileSync(D + 'laser/roofs.json', JSON.stringify(out));
console.log('points on roofs', n, tally);
