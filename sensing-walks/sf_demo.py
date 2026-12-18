"""Sensing Walks: San Francisco blind-spot demo data.

Builds a 150 m grid over San Francisco and, for each land cell, computes:
  lst      warm-season Landsat 8/9 land surface temperature (deg C, median 2023-2025)
  canfrac  share of the cell covered by tree canopy > 3 m (1 m canopy height model)
  ch       mean canopy height (m)
  shot     number of good-quality NASA GEDI lidar shots that landed in the cell
Writes data/sf_grid.geojson for index.html.

Run:  pip install earthengine-api geopandas shapely
      earthengine authenticate
      python sf_demo.py --project YOUR_GEE_PROJECT
"""
import argparse, json
import ee, shapely

p = argparse.ArgumentParser()
p.add_argument("--project", required=True, help="Google Cloud project registered for Earth Engine")
p.add_argument("--years", default="2023,2025", help="first,last year for Landsat composite")
p.add_argument("--months", default="6,10", help="first,last month (SF warms Sep-Oct; Jun-Aug is foggy)")
p.add_argument("--cell", type=int, default=150, help="grid cell size in m")
p.add_argument("--canopy", choices=["meta", "ndvi"], default="meta",
               help="meta = Meta/WRI 1 m canopy height; ndvi = Sentinel-2 NDVI fallback")
p.add_argument("--out", default="data/sf_grid.geojson")
a = p.parse_args()
ee.Initialize(project=a.project)
y0, y1 = map(int, a.years.split(",")); m0, m1 = map(int, a.months.split(","))

# --- Area: mainland San Francisco (drops Farallon Islands), land only
county = ee.FeatureCollection("TIGER/2018/Counties").filter(ee.Filter.eq("GEOID", "06075")).geometry()
sf = county.intersection(ee.Geometry.Rectangle([-122.52, 37.70, -122.35, 37.84]), 1)
land = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map").neq(80).rename("land")

# --- Landsat 8/9 Collection 2 L2 surface temperature
def prep(img):
    clear = img.select("QA_PIXEL").bitwiseAnd(0b11111).eq(0)  # fill, dilated cloud, cirrus, cloud, shadow
    lst = img.select("ST_B10").multiply(0.00341802).add(149.0).subtract(273.15)
    return lst.updateMask(clear).rename("lst")

ls = (ee.ImageCollection("LANDSAT/LC08/C02/T1_L2").merge(ee.ImageCollection("LANDSAT/LC09/C02/T1_L2"))
      .filterBounds(sf)
      .filter(ee.Filter.calendarRange(y0, y1, "year"))
      .filter(ee.Filter.calendarRange(m0, m1, "month")))
n_scenes = ls.size()
lst = ls.map(prep).median().addBands(land)

# --- Canopy
if a.canopy == "meta":
    ch = (ee.ImageCollection("projects/meta-forest-monitoring-okw37/assets/CanopyHeight")
          .filterBounds(sf).mosaic().select(0).rename("ch"))
    canopy = ch.gt(3).rename("canfrac").addBands(ch)
    canopy_scale = 5
else:  # fallback: green fraction from Sentinel-2 (not height)
    s2 = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(sf)
          .filter(ee.Filter.calendarRange(y0, y1, "year")).filter(ee.Filter.calendarRange(m0, m1, "month"))
          .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 20)).median())
    ndvi = s2.normalizedDifference(["B8", "B4"])
    canopy = ndvi.gt(0.5).rename("canfrac").addBands(ndvi.rename("ch"))
    canopy_scale = 10

# --- GEDI L2A: count good shots (25 m footprints) over the whole mission
def shots(img):
    ok = img.select("quality_flag").eq(1).And(img.select("degrade_flag").eq(0))
    return ok.unmask(0).rename("shot")
gedi = ee.ImageCollection("LARSE/GEDI/GEDI02_A_002_MONTHLY").filterBounds(sf).map(shots).sum()

# --- Grid and zonal stats
grid = sf.coveringGrid("EPSG:32610", a.cell)
fc = lst.reduceRegions(grid, ee.Reducer.mean(), 30)
fc = canopy.reduceRegions(fc, ee.Reducer.mean(), canopy_scale)
fc = gedi.reduceRegions(fc, ee.Reducer.sum().setOutputs(["shot"]), 25)
fc = (fc.filter(ee.Filter.gt("land", 0.5)).filter(ee.Filter.notNull(["lst", "canfrac"]))
        .select(["lst", "canfrac", "ch", "shot"]))

# ERA5-Land: how many ~9 km weather-model cells cover the whole city
era = ee.ImageCollection("ECMWF/ERA5_LAND/MONTHLY_AGGR").first().select("temperature_2m")
era_px = era.reduceRegion(ee.Reducer.count(), sf, era.projection().nominalScale()).get("temperature_2m")

print("Computing ... (1-3 min)")
gdf = ee.data.computeFeatures({"expression": fc, "fileFormat": "GEOPANDAS_GEODATAFRAME"})
gdf = gdf.set_crs(4326, allow_override=True)
gdf["geometry"] = shapely.set_precision(gdf.geometry.values, 1e-5)
for c, d in [("lst", 2), ("canfrac", 3), ("ch", 1)]:
    gdf[c] = gdf[c].round(d)
gdf["shot"] = gdf["shot"].fillna(0).round().astype(int)

out = json.loads(gdf[["lst", "canfrac", "ch", "shot", "geometry"]].to_json())
out["metadata"] = {
    "city": "San Francisco", "cell_m": a.cell, "years": [y0, y1], "months": [m0, m1],
    "landsat_scenes": n_scenes.getInfo(), "era5_cells": era_px.getInfo(),
    "canopy_source": "Meta/WRI 1 m canopy height (>3 m)" if a.canopy == "meta" else "Sentinel-2 NDVI > 0.5",
}
with open(a.out, "w") as f:
    json.dump(out, f, separators=(",", ":"))
print(f"Wrote {len(gdf)} cells to {a.out}; metadata: {out['metadata']}")
