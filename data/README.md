# Data

Data files are not tracked by git (too large). This file describes how to download each source
so anyone can rebuild `data/raw/` from scratch.

## Overview

| Source | Used for | Folder | Status |
|---|---|---|---|
| Annual NLCD land cover | Target (new development) and land cover features | `data/raw/NLCD/` | Downloaded |
| TIGER/Line counties 2024 | Study area mask (5 counties) | `data/raw/tl_2024_us_county/` | Downloaded |
| USGS 3DEP DEM (1 arc-second) | Elevation and slope features | `data/raw/DEM/` | URLs listed, not downloaded |
| TIGER/Line roads | Distance to roads | — | Not started |
| Population (NHGIS) | Population features | — | Not started |
| Edwards Aquifer zones (TCEQ) | Aquifer implications | — | Not started |
| Transit | Transit implications | — | Not started |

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
- **Delivery:** Download each URL in `sources/dem_urls.txt` into `data/raw/DEM/`.
- **Check:** 9 files named `USGS_1_<tile>_<date>.tif`.

## Not started yet

Add a section for each of these when it is downloaded, following the same pattern.

- **TIGER/Line roads:** one file per county per year, available from 2007.
- **Population:** NHGIS.
- **Edwards Aquifer zones:** TCEQ.
- **Transit.**
