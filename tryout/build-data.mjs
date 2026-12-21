// Try-out only: turns the city's downloads into one small map file and fetches the aerial photo tiles.
import fs from 'node:fs';
import path from 'node:path';

const HOME = { lon: -73.974147, lat: 40.611454 };
const BOX = { w: -73.9785, e: -73.9698, s: 40.6083, n: 40.6146 };
// Buildings and streets reach further than the photo (the bakery to the north, the synagogue on Ocean Parkway):
// data/footprints.json and data/streets.json are downloaded for this box.
const DATA_BOX = { w: -73.9785, e: -73.965, s: 40.6075, n: 40.618 };
const INNER = { w: -73.9758, e: -73.9706, s: 40.6102, n: 40.6134 };
const TILES = 'https://tiles.arcgis.com/tiles/yG5s3afENB5iO9fj/arcgis/rest/services/NYC_Orthos_2024/MapServer/tile';
const FT = 0.3048;

const kx = Math.cos((HOME.lat * Math.PI) / 180) * 111320;
const kz = 110574;
const local = ([lon, lat]) => [+((lon - HOME.lon) * kx).toFixed(2), +(-(lat - HOME.lat) * kz).toFixed(2)];

const tileX = (lon, z) => Math.floor(((lon + 180) / 360) * 2 ** z);
const tileY = (lat, z) => {
  const r = (lat * Math.PI) / 180;
  return Math.floor(((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * 2 ** z);
};
const lonOf = (x, z) => (x / 2 ** z) * 360 - 180;
const latOf = (y, z) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / 2 ** z))) * 180) / Math.PI;

async function tilesFor(box, z) {
  const out = [];
  const jobs = [];
  for (let x = tileX(box.w, z); x <= tileX(box.e, z); x++) {
    for (let y = tileY(box.n, z); y <= tileY(box.s, z); y++) {
      const file = `data/tiles/${z}_${x}_${y}.jpg`;
      const [x0, z0] = local([lonOf(x, z), latOf(y, z)]);
      const [x1, z1] = local([lonOf(x + 1, z), latOf(y + 1, z)]);
      out.push({ file, x0, z0, x1, z1, z });
      if (!fs.existsSync(file)) jobs.push({ url: `${TILES}/${z}/${y}/${x}`, file });
    }
  }
  let i = 0;
  let failed = 0;
  await Promise.all(
    Array.from({ length: 12 }, async () => {
      while (i < jobs.length) {
        const job = jobs[i++];
        try {
          const res = await fetch(job.url);
          if (!res.ok) throw new Error(res.status);
          fs.writeFileSync(job.file, Buffer.from(await res.arrayBuffer()));
        } catch {
          failed++;
        }
      }
    }),
  );
  console.log(`zoom ${z}: ${out.length} tiles, ${jobs.length} fetched, ${failed} failed`);
  return out.filter((t) => fs.existsSync(t.file));
}

fs.mkdirSync('data/tiles', { recursive: true });

const footprints = JSON.parse(fs.readFileSync('data/footprints.json', 'utf8'));
const buildings = [];
for (const f of footprints) {
  const h = (parseFloat(f.height_roof) || 12) * FT;
  for (const poly of f.the_geom.coordinates) {
    const ring = poly[0].slice(0, -1).map(local);
    if (ring.length >= 3) buildings.push({ bin: f.bin, h: +h.toFixed(1), ring });
  }
}

const rows = JSON.parse(fs.readFileSync('data/streets.json', 'utf8'));
const streets = [];
for (const r of rows) {
  if (r.stname_label === 'ALLEY' || /BIKE PATH/.test(r.stname_label || '')) continue;
  for (const line of r.the_geom.coordinates) {
    streets.push({
      name: r.stname_label,
      width: +((parseFloat(r.streetwidth) || 30) * FT).toFixed(1),
      dir: r.trafdir,
      pts: line.map(local),
    });
  }
}

const tiles = [...(await tilesFor(BOX, 19)), ...(await tilesFor(INNER, 20))];

const places = [
  { id: 'home', label: 'Home', at: local([-73.974147, 40.611454]) },
  { id: 'grandma', label: 'Grandma', at: local([-73.971792, 40.612322]) },
  { id: 'bakery', label: 'Bakery', at: local([-73.970589, 40.616661]) },
  { id: 'synagogue', label: 'Synagogue', at: local([-73.966975, 40.608915]) },
];

fs.writeFileSync('data/map.json', JSON.stringify({ home: HOME, buildings, streets, tiles, places }));
console.log(`buildings ${buildings.length}, street pieces ${streets.length}, tiles ${tiles.length}, map.json ${(fs.statSync('data/map.json').size / 1024).toFixed(0)} KB`);
console.log('places', JSON.stringify(places));
