# Data

Data files are not tracked by git (too large). This file describes how to download each source
so anyone can rebuild `data/raw/` from scratch.

## Overview

| Source | Used for | Folder | Status |
|---|---|---|---|
| Annual NLCD land cover | Target (new development) and land cover features | `data/raw/NLCD/` | Downloaded |
| TIGER/Line counties 2024 | Study area mask (5 counties) | `data/raw/tl_2024_us_county/` | Downloaded |
| USGS 3DEP DEM (1 arc-second) | Elevation and slope features | `data/raw/DEM/` | Downloaded |
| TIGER/Line roads | Distance to roads | `data/raw/Roads/` | Downloaded |
| Population (NHGIS) | Population density | `data/raw/Population/` | Downloaded |
| Edwards Aquifer zones (TCEQ) | Aquifer implications | — | Future work |
| Transit | Transit implications | — | Future work |

## Study area

The 5-county Austin region: Travis (48453), Williamson (48491), Hays (48209),
Bastrop (48021) and Caldwell (48055). Numbers in parentheses are the county GEOIDs.

Rasters are downloaded for a rectangle slightly larger than the counties, so cells near the
county borders still have neighbors for neighborhood features. Statistics use only the cells
inside the counties (`austin_mask` in `notebooks/01_explore_nlcd.ipynb`).

## Annual NLCD land cover

- **What:** Land cover class for every 30 m cell, one file per year, 2005–2025.
  Collection 1 Version 2 (`C1V2` in the file names).
- **Where:** MRLC Data Viewer, https://www.mrlc.gov/viewer/ (Data Download tab).
- **What to choose:**
  - Product: **Annual NLCD Land Cover** (`LndCov`). Not "Land Cover Reference Data", which is a
    different product (sample points used to check accuracy).
  - Years: 2005–2025.
  - Area: upload this GeoJSON. The coordinates must be in **Web Mercator (EPSG:3857, meters)**;
    the viewer does not accept longitude/latitude degrees or a bare `Polygon`.

    ```json
    {"type":"FeatureCollection","features":[{"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":[[[-10953838,3439440],[-10775727,3439440],[-10775727,3639244],[-10953838,3639244],[-10953838,3439440]]]}}]}
    ```

- **Delivery:** MRLC emails a download link. Unzip the files into `data/raw/NLCD/`.
- **Check:** 21 `.tiff` files named `Annual_NLCD_LndCov_<year>_CU_C1V2_<id>.tiff` (about 117 MB
  in total), plus `.xml` metadata and a legend `.csv`. Every year should have the same grid:
  5821 × 5218 cells, 30 m pixels, value 250 = no data.
- **Downloaded:** 2026-10-29.

## TIGER/Line counties

- **What:** Boundaries of all US counties, 2024 (shapefile, EPSG:4269).
- **Where:** https://www2.census.gov/geo/tiger/TIGER2024/COUNTY/tl_2024_us_county.zip
- **Delivery:** Unzip into `data/raw/tl_2024_us_county/`.
- **Check:** `tl_2024_us_county.shp` has 3,235 counties. The 5 study counties together cover
  11,079 km².

## USGS 3DEP DEM

- **What:** Elevation, 1 arc-second (about 30 m), from The National Map.
- **Where:** https://apps.nationalmap.gov/downloader/ (Elevation Products, 1 arc-second DEM).
- **What to choose:** The 9 tiles covering the study area (n30–n32 × w097–w099), newest version
  of each. The exact links are in [`sources/dem_urls.txt`](sources/dem_urls.txt).
- **Delivery:** Run `python src/download_dem.py`. It downloads each URL in
  `sources/dem_urls.txt` into `data/raw/DEM/` and skips tiles that are already there.
- **Check:** 9 files named `USGS_1_<tile>_<date>.tif`, about 55 MB each.

## TIGER/Line roads

- **What:** Road lines from the Census Bureau, one zip file (shapefile) per county per year.
- **Counties:** the 21 counties that overlap the NLCD download box: the 5 study counties plus
  Burnet, Milam, Fayette, Bell, Lee, Guadalupe, Comal, Gonzales, Blanco, Lavaca, Bexar,
  Burleson, Lampasas, Llano, Falls and Colorado (GEOIDs in `src/download_roads.py`). Roads are
  needed for the whole box so that cells near the study-area border get correct distances to
  roads. Washington, Robertson and San Saba only touch the box and are left out.
- **Years:** 2007, 2008, 2009, 2010, 2015, 2020, 2025. These are the start years of the
  prediction windows (training 2007–2010, validation 2015, test 2020, forecast 2025). Features
  come from the start year, so roads from other years are not needed. TIGER has no county road
  files before 2007.
- **Where:** https://www2.census.gov/geo/tiger/. The folder layout changes over time:

  | Years | URL pattern |
  |---|---|
  | 2007 | `TIGER2007FE/48_TEXAS/{geoid}_{name}/fe_2007_{geoid}_edges.zip` |
  | 2008–2009 | `TIGER{year}/48_TEXAS/{geoid}_{name}_County/tl_{year}_{geoid}_edges.zip` |
  | 2010 and later | `TIGER{year}/ROADS/tl_{year}_{geoid}_roads.zip` |

- **Edges vs roads:** before 2010 there is no roads file, only **edges**, which contain every
  line on the Census map (roads, rivers, railways, boundaries). Keep only the rows whose `MTFCC`
  code is a road for cars (the `ROAD_MTFCC` list in `notebooks/02_align_layers.ipynb`): this
  drops rivers, railways and boundaries, and also walkways, bike paths and medians. Major roads
  are `S1100` (primary) and `S1200` (secondary).
- **Delivery:** Run `python src/download_roads.py`. It saves the zip files into
  `data/raw/Roads/` and skips files that are already there. No need to unzip: geopandas reads
  the zip directly.
- **Reading the zips:** name the shapefile inside the zip explicitly,
  `gpd.read_file(f'/vsizip/{file}/{file.stem}.shp')`. With just the zip path, GDAL sometimes
  fails at random with "Support only 1 file in archive".
- **Check:** 147 zip files (21 counties × 7 years): 63 `edges` files for 2007–2009 and 84
  `roads` files for 2010–2025.
- **Caveat:** changes between years are partly the Census improving its maps, not only new
  roads. The number of lines can even drop, because short road pieces get merged into longer
  ones. Line counts are not a measure of road growth; edges files are also cut into much
  shorter pieces than roads files.
- **Downloaded:** 2026-11-04.

## Population (NHGIS)

- **What:** Total population per census block group (a neighborhood of about 600–3,000
  people), on the 2010 block group borders.
- **Years:** 2000, 2010, 2015 and 2020. Each start year uses the newest population known at
  that time: 2000 for 2007–2009, 2010 for 2010, 2015 for 2015, 2020 for 2020 and 2025.
- **Where:** IPUMS NHGIS Data Finder, https://data2.nhgis.org/main (free account needed).
- **What to choose:**
  - Time series table **CL8. Total Population**, standardized to 2010; years 2000, 2010,
    2020; geographic level Block Group. NHGIS has moved the 2000 and 2020 counts onto the
    2010 borders, so all years fit one set of shapes (2000 values are estimates with decimals).
  - Source table **B01003. Total Population** from dataset `2011_2015_ACS5a` (American
    Community Survey 5-year, 2011–2015); geographic level Block Group. Not the 1-year
    `ACS1` datasets, which have no block groups.
  - GIS file **2010, Block Group, Texas, 2010 TIGER/Line +**.
  - Geographic extent Texas; Standard structure (CSV); time varies by column.
- **Delivery:** Two zips, `nhgis0001_csv.zip` and `nhgis0001_shape.zip`. Unzip both into
  `data/raw/Population/`, and unzip the inner zip in the shape folder too, giving
  `nhgis0001_csv/*.csv` and `nhgis0001_shape/TX_blck_grp_2010.shp`.
- **Columns used:** `GISJOIN` (join key, in every file), `COUNTYA` (county code),
  `CL8AA2000` / `CL8AA2010` / `CL8AA2020` (CL8), `ADKWE001` (ACS estimate), `ALAND10`
  (land area in m², from the shapes). The codebook `.txt` files explain every column.
- **Check:** both CSVs have 15,811 Texas block groups and the shapefile 15,799. In the 21
  road counties all 2,583 block groups have a shape; total population 3.28 M (2000),
  4.23 M (2010), 4.56 M (2015), 5.26 M (2020).
- **Downloaded:** 2026-11-05.

## Processed data

Everything in `data/processed/` is calculated from `data/raw/` by the notebooks, and every
file sits on the NLCD grid (5821 × 5218, 30 m). The notebooks overwrite these files on every
run, so delete and rebuild them whenever in doubt (Restart → Run All).

| File(s) | Made by | Contents |
|---|---|---|
| `dem_30m.tif` | `02_align_layers` | Elevation (m), float32, NaN = no data |
| `roads/roads_{all,major}_{year}.tif` | `02_align_layers` | 1 = road in the cell, 0 = no road, uint8 |
| `population_density/pop_density_{year}.tif` | `02_align_layers` | People per km² of land (2000, 2010, 2015, 2020), float32, NaN = no data |
| `slope_30m.tif` | `03_features` | Slope (degrees), float32 |
| `road_dis/roads_dis_{all,major}_{year}.tif` | `03_features` | Distance to the nearest road (whole meters), uint16 |
| `tables/table_{year}.parquet` (2007–2010, 2015, 2020) | `04_training_tables` | Random sample of 1 million eligible cells per window (start year → start year + 5): `start_year`, `land_cover`, `elevation`, `slope`, `dist_road_major`, `dist_road_all`, `pop_density`, `dev_share_small`, `dev_share_large`, `row`, `col`, `target` (0/1) |
| `tables/table_2025.parquet` | `src/build_forecast_table.py` | Every undeveloped cell in 2025 (9.37 million) with the same features and no target, for the 2025→2030 forecast |

## Future work

Not downloaded. These were planned for overlays on the forecast, not as model features; add a
section for each one when it is downloaded, following the same pattern.

- **Edwards Aquifer zones:** TCEQ.
- **Transit:** e.g. CapMetro stops.
