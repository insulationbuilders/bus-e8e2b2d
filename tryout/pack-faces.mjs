// Packs the family's face pictures into faces.bin, locked (AES-256-GCM), so the public page never shows them by itself.
// The pictures and the key stay in ../private (not in git). The game opens faces.bin only when its address ends in #f=<key>.
//   node pack-faces.mjs      -> writes faces.bin, and ../private/faces-link.txt with the family's link
import fs from 'node:fs';
import path from 'node:path';
import { webcrypto as crypto } from 'node:crypto';

const here = path.dirname(new URL(import.meta.url).pathname);
const priv = path.join(here, '..', 'private');
const keyFile = path.join(priv, 'faces-key.txt');
const b64u = (buf) => Buffer.from(buf).toString('base64url');

let raw;
if (fs.existsSync(keyFile)) raw = Buffer.from(fs.readFileSync(keyFile, 'utf8').trim(), 'base64url');   // the same key every time: old links keep working
else { raw = Buffer.from(crypto.getRandomValues(new Uint8Array(32))); fs.writeFileSync(keyFile, b64u(raw) + '\n', { mode: 0o600 }); }

const faces = {};
for (const f of fs.readdirSync(path.join(priv, 'faces'))) {
  if (!f.endsWith('.jpg')) continue;
  faces[f.replace(/\.jpg$/, '')] = 'data:image/jpeg;base64,' + fs.readFileSync(path.join(priv, 'faces', f)).toString('base64');
}
const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt']);
const iv = crypto.getRandomValues(new Uint8Array(12));
const locked = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, new TextEncoder().encode(JSON.stringify(faces))));
fs.writeFileSync(path.join(here, 'faces.bin'), Buffer.concat([Buffer.from(iv), Buffer.from(locked)]));
fs.writeFileSync(path.join(priv, 'faces-link.txt'), `https://insulationbuilders.github.io/bus-e8e2b2d/index.html#f=${b64u(raw)}\n`, { mode: 0o600 });
console.log(`faces.bin: ${Object.keys(faces).join(', ')} (${fs.statSync(path.join(here, 'faces.bin')).size} bytes). The family's link is in private/faces-link.txt`);
