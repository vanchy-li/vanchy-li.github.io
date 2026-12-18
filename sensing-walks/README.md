# Sensing Walks: San Francisco blind-spot demo

Compares Landsat surface temperature, 1 m tree canopy height, NASA GEDI lidar coverage and ERA5-Land resolution on a 150 m grid.

## Run
1. `pip install earthengine-api geopandas shapely`
2. `earthengine authenticate`
3. `python sf_demo.py --project YOUR_GEE_PROJECT`  (writes `data/sf_grid.geojson`)
   - If the Meta canopy asset errors: add `--canopy ndvi`
4. Preview: `python -m http.server` then open http://localhost:8000
5. Publish: push this folder to your GitHub Pages repo (e.g. `vanchy-li.github.io/sensing-walks/`)

## Add airborne LiDAR (USGS 3DEP)
6. `conda install -c conda-forge python-pdal pyproj numpy`
7. Quick test on one neighborhood: `python lidar_sf.py --area mission` (a few minutes)
8. Whole city: `python lidar_sf.py` (about 30-90 min, depends on your connection)
   - `python lidar_sf.py --list` shows the 3DEP surveys covering SF; pick one with `--resource NAME`
   - Areas: mission, tenderloin, bayview, sunset
The page shows three extra layers once LiDAR fields exist: LiDAR canopy, sensor disagreement, building height.

## How "blind spots" are defined
A straight line is fit between canopy share and surface temperature across all blocks. Canopy comes from LiDAR where available, else from imagery. A block is a blind spot when its temperature sits more than 1.5 standard deviations above (hotter) or below (cooler) what its canopy predicts.
