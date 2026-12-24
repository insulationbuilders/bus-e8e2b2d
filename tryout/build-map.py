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
# west of McDonald Avenue to the water round Mill Basin (the southwest corner, by Gravesend, is left out)
AREA = [(-73.9785, 40.6075), (-73.942, 40.6075), (-73.932, 40.5995), (-73.8975, 40.5995), (-73.8975, 40.6200), (-73.9785, 40.6200)]
FT = 0.3048

A, E2 = 6378137.0, 0.00669437999014
_s2 = math.sin(math.radians(HOME[1])) ** 2
KX = math.radians(1) * A * math.cos(math.radians(HOME[1])) / math.sqrt(1 - E2 * _s2)
KZ = math.radians(1) * A * (1 - E2) / (1 - E2 * _s2) ** 1.5
def local(p, nd=2): return [round((p[0] - HOME[0]) * KX, nd), round(-(p[1] - HOME[1]) * KZ, nd)]

PLACES = [
    ('home', 'Home', (-73.974147, 40.611454)),
    ('grandma', 'Grandma', (-73.971792, 40.612322)),
    ('bakery', 'Bakery', (-73.970589, 40.616661)),
    ('synagogue', 'Synagogue', (-73.966975, 40.608915)),
    ('friend', 'Friend', (-73.968868, 40.61164)),
    ('dad', 'Dad', (-73.948651, 40.612053)),
    ('school', 'School', (-73.941932, 40.618589)),
    ('meat', 'Meat store', (-73.969615, 40.609035)),        # 482 Avenue P, the spot moved 10 m to its front on Avenue P
    ('mall', 'Mall', (-73.92009, 40.61105)),                # Kings Plaza, its front on Avenue U
    ('park', 'Park', (-73.930048, 40.604745)),              # Marine Park's nature trail, on Avenue U at East 33 Street; what is inside is made up
    ('water', 'Mill Basin', (-73.91563, 40.61414)),   # Avenue U beside the water, on a stretch Google photographed (that bit of Riviera Drive never was)
    ('gas', 'Gas station', (-73.973802, 40.608974)),        # 2524 65 Street, between 65 Street and Avenue P
]

def download():
    poly = 'POLYGON((%s))' % ', '.join(f'{x} {y}' for x, y in AREA + AREA[:1])
    here = f"intersects(the_geom,'{poly}')"
    xs, ys = [p[0] for p in AREA], [p[1] for p in AREA]
    for name, res, sel, where in [
        ('footprints', '5zhs-2jue', 'bin,height_roof,ground_elevation,feature_code,construction_year,base_bbl,mappluto_bbl,the_geom', here),
        ('streets', 'inkn-q76z', 'stname_label,streetwidth,trafdir,the_geom', here),
        ('water', 'pjs3-c3z5', 'name,feat_code,the_geom', here),
        ('lots', '64uk-42ks', 'bbl,address,bldgclass,yearbuilt,numfloors,proxcode,retailarea', f'latitude between {min(ys)} and {max(ys)} and longitude between {min(xs)} and {max(xs)}'),   # PLUTO: what each building is
    ]:
        subprocess.run(['curl', '-s', '--get', f'https://data.cityofnewyork.us/resource/{res}.json', '--data-urlencode', f'$select={sel}',
                        '--data-urlencode', f'$where={where}', '--data-urlencode', '$limit=60000', '-o', os.path.join(D, name + '.json')], check=True)

def point_in(ring, x, z):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        a, b = ring[i], ring[j]
        if (a[1] > z) != (b[1] > z) and x < (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) + a[0]: inside = not inside
        j = i
    return inside

# ---------- what a building looks like ----------
# From the city's own records (PLUTO): what it is, when it was built, whether it stands free. Kinds, as the page draws them:
SHED, HOUSE, FLATS, SHOPS, STORE, HALL = range(6)   # a garage or shed; a house; an apartment house; flats over shops; a store alone; school, synagogue, mall...
BRICK, SIDING, STUCCO = range(3)
NOT_STREETS = ('ALLEY', 'BIKE PATH', 'GREENWAY', 'PEDESTRIAN', 'WALK', 'BELT P', 'CONNECTOR', 'DRIVEWAY', 'DRWY', 'BASIN BRG', 'MARINE PKWY')
def same_street(address, name):
    a = ' ' + (address or '').upper() + ' '
    for long, short in [('AVENUE', 'AVE'), ('STREET', 'ST'), ('EAST', 'E'), ('WEST', 'W'), ('PARKWAY', 'PKWY'), ('ROAD', 'RD'), ('PLACE', 'PL'), ('DRIVE', 'DR'), ('HIGHWAY', 'HWY')]: a = a.replace(f' {long} ', f' {short} ')
    return f' {name} ' in a
def kind_of(f, lot, h, area):
    c = (lot or {}).get('bldgclass') or ''
    if f.get('feature_code') == '5110' or h < 3.2 and area < 60: return SHED
    if c[:1] in 'AB' and c: return HOUSE
    if c[:1] == 'S': return SHOPS if h > 5.5 else STORE
    if c[:1] == 'K' or c[:1] == 'G': return STORE if h < 8 and area < 2500 else HALL
    if c[:1] in 'CDR' and c: return SHOPS if float((lot or {}).get('retailarea') or 0) > 0 and h > 5.5 else FLATS if h > 8.5 or c[:1] == 'D' else HOUSE
    if c[:1] in 'WMPQIJHLOVEFTYZ' and area > 180: return HALL
    return HOUSE
def skin_of(kind, lot, seed):
    if kind != HOUSE: return BRICK if kind != HALL or seed % 5 else STUCCO
    year, free = int(lot.get('yearbuilt') or 1930), (lot.get('proxcode') or '1') == '1'
    if not free: return BRICK if seed % 10 < 8 else STUCCO
    if year < 1945: return [SIDING, SIDING, SIDING, STUCCO, STUCCO, BRICK, BRICK, SIDING][seed % 8]
    return [BRICK, BRICK, BRICK, SIDING, STUCCO, BRICK][seed % 6]

def main():
    if '--offline' not in sys.argv: download()
    load = lambda n: json.load(open(os.path.join(D, n + '.json')))
    fp, st, water = load('footprints'), load('streets'), load('water')
    lots = {l['bbl'].split('.')[0]: l for l in load('lots')}
    laser = os.path.join(D, 'laser', 'roofs.json')
    roofs = json.load(open(laser)) if os.path.exists(laser) else {}   # the real roof shapes: node build-roofs.mjs
    assert isinstance(fp, list) and isinstance(st, list), 'the city did not answer with a list'

    streets = []
    for r in st:
        name = r.get('stname_label') or ''
        if any(w in name for w in NOT_STREETS): continue
        for line in r['the_geom']['coordinates']:
            streets.append(dict(name=name, width=round(float(r.get('streetwidth') or 30) * FT, 1), dir=r.get('trafdir'), pts=[local(p) for p in line]))
    # only streets joined to the rest: a stub at the edge of the map leads nowhere
    node = lambda p: (round(p[0]), round(p[1]))
    group = {}
    def root(k):
        while group.setdefault(k, k) != k: group[k] = group[group[k]]; k = group[k]
        return k
    for s in streets: group[root(node(s['pts'][0]))] = root(node(s['pts'][-1]))
    size = {}
    for s in streets: size[root(node(s['pts'][0]))] = size.get(root(node(s['pts'][0])), 0) + 1
    main_part = max(size, key=size.get)
    gone = [s['name'] for s in streets if root(node(s['pts'][0])) != main_part]
    streets = [s for s in streets if root(node(s['pts'][0])) == main_part]
    print('streets', len(streets), 'left out as joined to nothing:', len(gone), sorted(set(gone)))

    SEG, segs = 40, {}
    for s in streets:
        for a, b in zip(s['pts'], s['pts'][1:]):
            for gx in range(int(min(a[0], b[0]) // SEG) - 1, int(max(a[0], b[0]) // SEG) + 2):
                for gz in range(int(min(a[1], b[1]) // SEG) - 1, int(max(a[1], b[1]) // SEG) + 2): segs.setdefault((gx, gz), []).append((a, b, s))
    def off_street(x, z, nx, nz):
        """How far the street is that this wall looks at (its curb), and which: None when it looks at no street."""
        best = None
        for a, b, s in segs.get((int(x // SEG), int(z // SEG)), []):
            dx, dz = b[0] - a[0], b[1] - a[1]; L = math.hypot(dx, dz) or 1
            t = max(0, min(1, ((x - a[0]) * dx + (z - a[1]) * dz) / L / L))
            vx, vz = a[0] + dx * t - x, a[1] + dz * t - z; d = math.hypot(vx, vz)
            if d > 45 or (vx * nx + vz * nz) < d * 0.75: continue
            d -= s['width'] / 2
            if best is None or d < best[0]: best = (d, s['name'])
        return best

    buildings, tally = [], {}
    for fi, f in enumerate(fp):
        h = float(f.get('height_roof') or 12) * FT
        for k, poly in enumerate(f['the_geom']['coordinates']):
            ring = [local(p, 1) for p in poly[0][:-1]]
            ring = [p for i, p in enumerate(ring) if math.hypot(p[0] - ring[i - 1][0], p[1] - ring[i - 1][1]) > 0.15]
            if len(ring) < 3: continue
            turn = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) / 2
            if turn < 0: ring.reverse()   # every ring the same way round, so the page knows which side is out
            area = abs(turn)
            if area < 6: continue
            lot = lots.get(f.get('mappluto_bbl')) or lots.get(f.get('base_bbl')) or {}
            kind = kind_of(f, lot, h, area)
            seed = 0
            for ch in str(f.get('bin')): seed = (seed * 31 + ord(ch)) % 9973
            # which walls look at a street (bits), and the one with the front door
            face, front, score = 0, 0, -1e9
            for i, a in enumerate(ring):
                b = ring[(i + 1) % len(ring)]; L = math.hypot(b[0] - a[0], b[1] - a[1])
                if L < 1.8 or i > 29: continue
                nx, nz = (b[1] - a[1]) / L, -(b[0] - a[0]) / L
                o = off_street((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, nx, nz)
                if not o: continue
                if o[0] < (9 if kind in (SHOPS, STORE) else 26): face |= 1 << i
                sc = min(L, 12) - o[0] * 0.8 + (14 if same_street(lot.get('address'), o[1]) else 0)
                if sc > score: score, front = sc, i + 1
            r = roofs.get(f'{fi}/{k}')
            roof = 0
            if r and r['t'] and kind == HOUSE:   # the laser's x, y are metres on a slightly simpler Earth: the same here within a few centimetres of a house
                cx, cz = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
                roof = [r['t'], round(r['h'] * 10), round(r['k'] * 100), round(r['x'] * 10), round(-r['y'] * 10), round(-r['a'] * 1000), round(r['e'] * 10)]
                if math.hypot(r['x'] - cx, -r['y'] - cz) > 9: roof = 0
            elif r and r['h'] > 2.4 and kind != SHED: h = r['h'] if abs(r['h'] - h) < 4 else h
            look = skin_of(kind, lot, seed)
            storeys = round(float(lot.get('numfloors') or 0)) if kind != SHED else 1
            if not 1 <= storeys <= 40 or not 2.4 < h / storeys < 5.5: storeys = max(1, round(h / 3.1))
            tally[kind] = tally.get(kind, 0) + 1
            buildings.append(dict(bin=f.get('bin'), h=round(h, 1), ring=ring, kind=kind, look=look, seed=seed, storeys=storeys, face=face, front=front, roof=roof, year=int(lot.get('yearbuilt') or 0)))
    print('kinds', tally, 'pitched', sum(1 for b in buildings if b['roof']), 'with a front', sum(1 for b in buildings if b['front']))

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

    # the water: outlines, cut to the map
    seas = []
    for w in water:
        for poly in w['the_geom']['coordinates']:
            rings = []
            for r in poly:
                q = [local(p, 1) for p in r[:-1]]; keep = [q[0]]
                for p in q[1:]:
                    if math.hypot(p[0] - keep[-1][0], p[1] - keep[-1][1]) > 2.5: keep.append(p)
                if len(keep) > 3: rings.append(keep)
            if rings: seas.append(rings)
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

    # buildings as short lists of whole numbers (tenths of a metre, each corner as the step from the one before): half the file
    special = {'3348773': 1}
    def packed(b):
        ring, was = [], (0, 0)
        for p in b['ring']:
            q = (round(p[0] * 10), round(p[1] * 10)); ring += [q[0] - was[0], q[1] - was[1]]; was = q
        out = [ring, round(b['h'] * 10), b['kind'] + b['look'] * 10 + b['storeys'] * 100 + (10000 if b['year'] > 1945 else 0), b['seed'], b['face'], b['front']]
        mark = special.get(b['bin'], 0)
        if b['roof'] or mark: out.append(b['roof'])
        if mark: out.append(mark)
        return out
    out = dict(home=dict(lon=HOME[0], lat=HOME[1]), k=[KX, KZ], buildings=[packed(b) for b in buildings], streets=streets, water=seas, places=places,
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
