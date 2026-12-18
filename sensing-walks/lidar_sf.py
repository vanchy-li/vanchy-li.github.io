"""Sensing Walks: add USGS 3DEP airborne LiDAR to the San Francisco grid.

Reads the public 3DEP point cloud (Entwine/EPT on AWS, no login needed) tile by tile,
computes height above ground, and adds these fields to each 150 m block in
data/sf_grid.geojson (made by sf_demo.py):

  l_canfrac  share of the block under LiDAR vegetation taller than 3 m
  l_ch       mean height of that canopy (m)
  l_bldfrac  share of the block covered by buildings (LiDAR class 6)
  l_bldh     mean building height (m)

Install (conda is easiest for PDAL):
  conda install -c conda-forge python-pdal pyproj numpy
Run sf_demo.py first, then:
  python lidar_sf.py                      # whole city, ~30-90 min depending on your connection
  python lidar_sf.py --area mission       # one neighborhood, a few minutes (quick test)
  python lidar_sf.py --list               # just show which 3DEP surveys cover SF
"""
import argparse, json, math, sys, time, urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np
from pyproj import Transformer

RESOURCES = "https://raw.githubusercontent.com/hobuinc/usgs-lidar/master/boundaries/resources.geojson"
AREAS = {  # lon/lat boxes for quick runs
    "mission":    (-122.428, 37.745, -122.405, 37.770),
    "tenderloin": (-122.422, 37.778, -122.405, 37.790),
    "bayview":    (-122.400, 37.715, -122.375, 37.740),
    "sunset":     (-122.510, 37.745, -122.470, 37.765),
}
UTM = "EPSG:32610"
NOISE = {7, 18}                 # low / high noise
NOT_VEG = {2, 6, 7, 9, 17, 18}  # ground, building, noise, water, bridge deck

ap = argparse.ArgumentParser()
ap.add_argument("--grid", default="data/sf_grid.geojson")
ap.add_argument("--resource", help="EPT survey name to use (default: newest one covering SF)")
ap.add_argument("--list", action="store_true", help="list 3DEP surveys covering SF and exit")
ap.add_argument("--area", choices=sorted(AREAS), help="process one neighborhood only")
ap.add_argument("--res", type=float, default=2.0, help="raster pixel size in m (also EPT read resolution)")
ap.add_argument("--cell", type=int, default=150, help="must match sf_demo.py --cell")
ap.add_argument("--tile", type=int, default=10, help="tile size in grid cells")
ap.add_argument("--workers", type=int, default=4)


def pick_resource(name=None, verbose=False):
    with urllib.request.urlopen(RESOURCES, timeout=60) as r:
        res = json.load(r)["features"]
    sf = (-122.52, 37.70, -122.35, 37.84)
    hits = []
    for f in res:
        xs, ys = [], []
        def walk(c):
            if isinstance(c[0], (int, float)): xs.append(c[0]); ys.append(c[1])
            else: [walk(k) for k in c]
        walk(f["geometry"]["coordinates"])
        if min(xs) < sf[2] and max(xs) > sf[0] and min(ys) < sf[3] and max(ys) > sf[1]:
            hits.append(f["properties"])
    if verbose or not hits:
        for h in hits: print(f"  {h['name']:45s} {h.get('count', 0):>14,} pts")
    if not hits: sys.exit("No 3DEP EPT survey found over San Francisco.")
    if name:
        sel = [h for h in hits if h["name"] == name]
        if not sel: sys.exit(f"{name} not among: {[h['name'] for h in hits]}")
        return sel[0]
    def year(h):  # newest survey first; names usually carry a year like _2019 or _B23
        import re
        m = re.findall(r"(?:19|20)\d\d", h["name"])
        return int(m[-1]) if m else 0
    return sorted(hits, key=lambda h: (year(h), h.get("count", 0)))[-1]


def cell_stats(x, y, z_hag, cls, x0, y0, ntile, cell, res):
    """Rasterize one tile at `res` m and summarize per grid cell. Returns {(ix,iy): stats}."""
    size = int(round(ntile * cell / res))
    col = np.floor((x - x0) / res).astype(int)
    row = np.floor((y - y0) / res).astype(int)
    ok = (col >= 0) & (col < size) & (row >= 0) & (row < size) & ~np.isin(cls, list(NOISE))
    col, row, h, c = col[ok], row[ok], z_hag[ok], cls[ok]
    idx = row * size + col
    covered = np.zeros(size * size, bool); covered[idx] = True
    veg = ~np.isin(c, list(NOT_VEG)) & (h > 0) & (h < 80)
    vegmax = np.full(size * size, -np.inf); np.maximum.at(vegmax, idx[veg], h[veg])
    bld = c == 6
    bldmax = np.full(size * size, -np.inf); np.maximum.at(bldmax, idx[bld], h[bld])
    is_bld = np.isfinite(bldmax) & (bldmax > 2)
    is_can = (vegmax > 3) & ~is_bld
    per = int(round(cell / res))
    out = {}
    shape = (size, size)
    cov, can, bl = covered.reshape(shape), is_can.reshape(shape), is_bld.reshape(shape)
    vm, bm = vegmax.reshape(shape), bldmax.reshape(shape)
    for j in range(ntile):
        for i in range(ntile):
            s = (slice(j * per, (j + 1) * per), slice(i * per, (i + 1) * per))
            n = cov[s].sum()
            if n < 0.25 * per * per: continue  # too little LiDAR coverage
            cmask, bmask = can[s], bl[s]
            out[(int(round(x0 / cell)) + i, int(round(y0 / cell)) + j)] = {
                "l_canfrac": round(float(cmask.sum() / n), 3),
                "l_ch": round(float(vm[s][cmask].mean()), 1) if cmask.any() else 0.0,
                "l_bldfrac": round(float(bmask.sum() / n), 3),
                "l_bldh": round(float(bm[s][bmask].mean()), 1) if bmask.any() else 0.0,
            }
    return out


def run_tile(ept_url, ix0, iy0, ntile, cell, res):
    import pdal
    x0, y0 = ix0 * cell, iy0 * cell
    w = ntile * cell
    buf = 30  # m, so height-above-ground has ground neighbors at tile edges
    to_merc = Transformer.from_crs(UTM, "EPSG:3857", always_xy=True)
    xs, ys = to_merc.transform([x0 - buf, x0 + w + buf, x0 - buf, x0 + w + buf],
                               [y0 - buf, y0 - buf, y0 + w + buf, y0 + w + buf])
    bounds = f"([{min(xs)}, {max(xs)}], [{min(ys)}, {max(ys)}])"
    pipe = pdal.Pipeline(json.dumps([
        {"type": "readers.ept", "filename": ept_url, "bounds": bounds, "resolution": res},
        {"type": "filters.range", "limits": "Classification![7:7],Classification![18:18]"},
        {"type": "filters.hag_nn"},
        {"type": "filters.reprojection", "out_srs": UTM},
    ]))
    if pipe.execute() == 0: return {}
    a = np.concatenate(pipe.arrays)
    return cell_stats(a["X"], a["Y"], a["HeightAboveGround"], a["Classification"], x0, y0, ntile, cell, res)


def main(a):
    t0 = time.time()
    res_meta = pick_resource(a.resource, verbose=a.list)
    if a.list: return
    ept = res_meta["url"]
    print(f"Using 3DEP survey {res_meta['name']} ({res_meta.get('count', 0):,} points)\n  {ept}")

    gj = json.load(open(a.grid))
    to_utm = Transformer.from_crs("EPSG:4326", UTM, always_xy=True)
    keys = []
    for f in gj["features"]:
        ring = f["geometry"]["coordinates"][0]
        lon = sum(p[0] for p in ring[:-1]) / (len(ring) - 1)
        lat = sum(p[1] for p in ring[:-1]) / (len(ring) - 1)
        if a.area:
            b = AREAS[a.area]
            if not (b[0] <= lon <= b[2] and b[1] <= lat <= b[3]): keys.append(None); continue
        x, y = to_utm.transform(lon, lat)
        keys.append((math.floor(x / a.cell), math.floor(y / a.cell)))
    tiles = sorted({(k[0] // a.tile * a.tile, k[1] // a.tile * a.tile) for k in keys if k})
    print(f"{sum(k is not None for k in keys)} blocks in {len(tiles)} tiles; reading at {a.res} m ...")

    stats = {}
    with ProcessPoolExecutor(a.workers) as ex:
        futs = {ex.submit(run_tile, ept, tx, ty, a.tile, a.cell, a.res): (tx, ty) for tx, ty in tiles}
        for n, fu in enumerate(as_completed(futs), 1):
            try: stats.update(fu.result())
            except Exception as e: print(f"  tile {futs[fu]} failed: {e}")
            print(f"  {n}/{len(tiles)} tiles  ({time.time() - t0:.0f} s)", end="\r")
    print()

    hit = 0
    for f, k in zip(gj["features"], keys):
        if k and k in stats:
            f["properties"].update(stats[k]); hit += 1
    gj.setdefault("metadata", {})["lidar"] = {
        "survey": res_meta["name"], "source": "USGS 3DEP airborne LiDAR (EPT on AWS)",
        "pixel_m": a.res, "area": a.area or "all", "blocks": hit}
    json.dump(gj, open(a.grid, "w"), separators=(",", ":"))
    print(f"Added LiDAR fields to {hit} blocks in {a.grid} ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main(ap.parse_args())
