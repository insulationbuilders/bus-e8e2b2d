"""Builds data/map.json for the try-out from the city's open data.

  python3 build-map.py            # downloads the buildings and streets, then writes data/map.json
  python3 build-map.py --offline  # uses data/footprints.json and data/streets.json as they are

Local coordinates: home is (0, 0), x = metres east, z = metres south, measured on the real (WGS84) Earth so that
the city's outlines sit on Google's 3D city too (the simple 111,320 m per degree was 0.4% short north to south:
3 m off by the school).
"""
import heapq, json, math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, 'data')
HOME = (-73.974147, 40.611454)
BOX = dict(w=-73.9785, e=-73.9395, s=40.6075, n=40.6200)   # west of McDonald Avenue to past the school on Kings Highway
FT = 0.3048

A, E2 = 6378137.0, 0.00669437999014
_s2 = math.sin(math.radians(HOME[1])) ** 2
KX = math.radians(1) * A * math.cos(math.radians(HOME[1])) / math.sqrt(1 - E2 * _s2)
KZ = math.radians(1) * A * (1 - E2) / (1 - E2 * _s2) ** 1.5
def local(p, nd=2): return [round((p[0] - HOME[0]) * KX, nd), round(-(p[1] - HOME[1]) * KZ, nd)]

# the aerial photo around home (stitched earlier by build-data.mjs + stitch.py): its corners as longitude, latitude
PHOTO = [
    ('data/ground-19.jpg', 19, (-73.97850037, 40.61499491), (-73.96957397, 40.60821853)),
    ('data/ground-20-west.jpg', 20, (-73.97609711, 40.61343124), (-73.97335052, 40.61004300)),
    ('data/ground-20-east.jpg', 20, (-73.97335052, 40.61343124), (-73.97026062, 40.61004300)),
]
PLACES = [
    ('home', 'Home', (-73.974147, 40.611454)),
    ('grandma', 'Grandma', (-73.971792, 40.612322)),
    ('bakery', 'Bakery', (-73.970589, 40.616661)),
    ('synagogue', 'Synagogue', (-73.966975, 40.608915)),
    ('friend', 'Friend', (-73.968868, 40.61164)),
    ('dad', 'Dad', (-73.948651, 40.612053)),
    ('school', 'School', (-73.941932, 40.618589)),
    ('meat', 'Meat store', (-73.969615, 40.609035)),        # 482 Avenue P, the spot moved 10 m to its front on Avenue P
    ('gas', 'Gas station', (-73.973802, 40.608974)),        # 2524 65 Street, between 65 Street and Avenue P
]

def download():
    poly = "POLYGON(({w} {s}, {e} {s}, {e} {n}, {w} {n}, {w} {s}))".format(**BOX)
    for name, res, sel, lim in [('footprints', '5zhs-2jue', 'bin,height_roof,the_geom', 60000), ('streets', 'inkn-q76z', 'stname_label,streetwidth,trafdir,the_geom', 10000)]:
        subprocess.run(['curl', '-s', '--get', f'https://data.cityofnewyork.us/resource/{res}.json', '--data-urlencode', f'$select={sel}',
                        '--data-urlencode', f"$where=intersects(the_geom,'{poly}')", '--data-urlencode', f'$limit={lim}', '-o', os.path.join(D, name + '.json')], check=True)

def point_in(ring, x, z):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        a, b = ring[i], ring[j]
        if (a[1] > z) != (b[1] > z) and x < (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) + a[0]: inside = not inside
        j = i
    return inside

def main():
    if '--offline' not in sys.argv: download()
    fp = json.load(open(os.path.join(D, 'footprints.json')))
    st = json.load(open(os.path.join(D, 'streets.json')))
    assert isinstance(fp, list) and isinstance(st, list), 'the city did not answer with a list'

    streets = []
    for r in st:
        name = r.get('stname_label') or ''
        if name == 'ALLEY' or 'BIKE PATH' in name: continue
        for line in r['the_geom']['coordinates']:
            streets.append(dict(name=name, width=round(float(r.get('streetwidth') or 30) * FT, 1), dir=r.get('trafdir'), pts=[local(p) for p in line]))

    buildings = []
    for f in fp:
        h = float(f.get('height_roof') or 12) * FT
        for poly in f['the_geom']['coordinates']:
            ring = [local(p, 1) for p in poly[0][:-1]]
            if len(ring) >= 3: buildings.append(dict(bin=f.get('bin'), h=round(h, 1), ring=ring))

    # A footprint that lies over a street's middle is a bridge or a station over the street, not a wall across it: left out,
    # or the bus would stop dead under the train line.
    CELL = 30
    grid = {}
    for i, b in enumerate(buildings):
        xs = [p[0] for p in b['ring']]; zs = [p[1] for p in b['ring']]
        for gx in range(int(min(xs) // CELL), int(max(xs) // CELL) + 1):
            for gz in range(int(min(zs) // CELL), int(max(zs) // CELL) + 1):
                grid.setdefault((gx, gz), []).append(i)
    over = set()
    for s in streets:
        for a, b in zip(s['pts'], s['pts'][1:]):
            n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) // 3))
            for k in range(n + 1):
                x = a[0] + (b[0] - a[0]) * k / n; z = a[1] + (b[1] - a[1]) * k / n
                for i in grid.get((int(x // CELL), int(z // CELL)), []):
                    if i not in over and point_in(buildings[i]['ring'], x, z): over.add(i)
    buildings = [b for i, b in enumerate(buildings) if i not in over]

    tiles = []
    for file, z, nw, se in PHOTO:
        (x0, z0), (x1, z1) = local(nw), local(se)
        tiles.append(dict(file=file, z=z, x0=x0, z0=z0, x1=x1, z1=z1))
    places = [dict(id=i, label=l, at=local(p)) for i, l, p in PLACES]

    # the way from home to the school along the streets: proof that it can be driven, and where the children wait
    key = lambda p: (round(p[0] * 2), round(p[1] * 2))
    nodes, adj = {}, {}
    for s in streets:
        for a, b in zip(s['pts'], s['pts'][1:]):
            ka, kb = key(a), key(b); nodes[ka] = a; nodes[kb] = b
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            adj.setdefault(ka, []).append((kb, d, s)); adj.setdefault(kb, []).append((ka, d, s))
    def nearest(p): return min(nodes, key=lambda k: math.hypot(nodes[k][0] - p[0], nodes[k][1] - p[1]))
    def path(p, q):
        src, dst = nearest(p), nearest(q)
        dist, prev, heap = {src: 0}, {}, [(0, src)]
        while heap:
            d, k = heapq.heappop(heap)
            if k == dst: break
            if d > dist.get(k, 1e18): continue
            for nk, w, s in adj.get(k, []):
                if d + w < dist.get(nk, 1e18): dist[nk] = d + w; prev[nk] = (k, s); heapq.heappush(heap, (d + w, nk))
        if dst not in dist: return None
        out, k = [], dst
        while k != src: pk, s = prev[k]; out.append((nodes[pk], nodes[k], s)); k = pk
        return out[::-1]
    at = {p['id']: p['at'] for p in places}
    way = path(at['home'], at['school'])
    assert way, 'no way from home to the school along the streets'
    total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b, _ in way)
    def along(frac):
        """A spot a share of the way along, moved to the middle of its block (not in a crossing)."""
        want, run = total * frac, 0
        for a, b, s in way:
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            if run + d >= want and d > 50:
                return dict(at=[round((a[0] + b[0]) / 2, 1), round((a[1] + b[1]) / 2, 1)], dir=[round((b[0] - a[0]) / d, 4), round((b[1] - a[1]) / d, 4)], street=s['name'], width=s['width'])
            run += d
        return None
    stops = [along(f) for f in (0.09, 0.36, 0.64)]
    names = []
    for _, _, s in way:
        if not names or names[-1] != s['name']: names.append(s['name'])

    out = dict(home=dict(lon=HOME[0], lat=HOME[1]), buildings=buildings, streets=streets, tiles=tiles, places=places,
               stops=[dict(at=s['at'], dir=s['dir'], width=s['width']) for s in stops])   # dir = the way the bus comes when driving from home
    p = os.path.join(D, 'map.json')
    json.dump(out, open(p, 'w'), separators=(',', ':'))
    xs = [q[0] for b in buildings for q in b['ring']]; zs = [q[1] for b in buildings for q in b['ring']]
    print(f"buildings {len(buildings)} ({len(over)} over a street left out), street pieces {len(streets)}, map.json {os.path.getsize(p) // 1024} KB")
    print(f"extent x {min(xs):.0f}..{max(xs):.0f}  z {min(zs):.0f}..{max(zs):.0f}   m per degree: lon {KX:.0f}, lat {KZ:.0f}")
    print('places', {k: v for k, v in at.items()})
    print(f"home to school by street: {total:.0f} m via {' > '.join(names)}")
    print('children wait at', stops)

main()
