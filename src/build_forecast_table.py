"""Build the unlabeled 2025 feature table used for the 2025–2030 forecast."""

from pathlib import Path
import glob

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from scipy.ndimage import uniform_filter


DEV = [21, 22, 23, 24]
COUNTY_GEOIDS = ["48453", "48491", "48209", "48021", "48055"]


def nlcd_path(year: int) -> str:
    matches = glob.glob(f"data/raw/NLCD/*LndCov_{year}_*.tiff")
    if not matches:
        raise FileNotFoundError(f"No NLCD file for {year}")
    return matches[0]


def read(path: str | Path) -> np.ndarray:
    with rasterio.open(path) as source:
        return source.read(1)


def build_table() -> pd.DataFrame:
    """Create one row per eligible 30 m cell with 2025-start features."""

    with rasterio.open(nlcd_path(2025)) as source:
        land_cover = source.read(1)
        shape = source.shape
        transform = source.transform
        crs = source.crs

    counties = gpd.read_file("data/raw/tl_2024_us_county/tl_2024_us_county.shp")
    counties = counties[counties["GEOID"].isin(COUNTY_GEOIDS)].to_crs(crs)
    mask = geometry_mask(counties.geometry, shape, transform, invert=True)

    developed = np.isin(land_cover, DEV)
    eligible = mask & (land_cover != 250) & (land_cover != 11) & ~developed
    rows, cols = np.nonzero(eligible)

    def share(size: int) -> np.ndarray:
        return uniform_filter(developed.astype(np.float32), size=size, mode="constant")

    table = pd.DataFrame(
        {
            "start_year": 2025,
            "land_cover": land_cover[rows, cols],
            "elevation": read("data/processed/dem_30m.tif")[rows, cols],
            "slope": read("data/processed/slope_30m.tif")[rows, cols],
            "dist_road_major": read("data/processed/road_dis/roads_dis_major_2025.tif")[rows, cols],
            "dist_road_all": read("data/processed/road_dis/roads_dis_all_2025.tif")[rows, cols],
            "pop_density": read("data/processed/population_density/pop_density_2020.tif")[rows, cols],
            "dev_share_small": share(5)[rows, cols],
            "dev_share_large": share(67)[rows, cols],
            "row": rows,
            "col": cols,
        }
    )
    return table


def main() -> None:
    output = Path("data/processed/tables/table_2025.parquet")
    output.parent.mkdir(parents=True, exist_ok=True)
    table = build_table()
    table.to_parquet(output, index=False)
    print(f"Saved {len(table):,} eligible 2025 cells to {output}")


if __name__ == "__main__":
    main()
