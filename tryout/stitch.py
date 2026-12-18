# Try-out only: joins the small aerial photo tiles into three big pictures, so the page loads 3 files, not 390.
import json, re
from PIL import Image

m = json.load(open('data/map.json'))
tiles = [t for t in m['tiles'] if 'tiles/' in t['file']]
out = []

def stitch(group, name):
    cells = [(int(a), int(b), t) for t in group for a, b in [re.search(r'_(\d+)_(\d+)\.jpg', t['file']).groups()]]
    xs = sorted({c[0] for c in cells}); ys = sorted({c[1] for c in cells})
    img = Image.new('RGB', (len(xs) * 256, len(ys) * 256))
    for x, y, t in cells:
        img.paste(Image.open(t['file']).convert('RGB'), ((x - xs[0]) * 256, (y - ys[0]) * 256))
    img.save(f'data/{name}.jpg', quality=84)
    out.append({'file': f'data/{name}.jpg', 'z': group[0]['z'],
                'x0': min(t['x0'] for t in group), 'z0': min(t['z0'] for t in group),
                'x1': max(t['x1'] for t in group), 'z1': max(t['z1'] for t in group)})
    print(name, img.size)

stitch([t for t in tiles if t['z'] == 19], 'ground-19')
fine = [t for t in tiles if t['z'] == 20]
cols = sorted({int(re.search(r'_(\d+)_\d+\.jpg', t['file']).group(1)) for t in fine})
half = cols[len(cols) // 2]
stitch([t for t in fine if int(re.search(r'_(\d+)_\d+\.jpg', t['file']).group(1)) < half], 'ground-20-west')
stitch([t for t in fine if int(re.search(r'_(\d+)_\d+\.jpg', t['file']).group(1)) >= half], 'ground-20-east')
m['tiles'] = out
json.dump(m, open('data/map.json', 'w'))
