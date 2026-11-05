import requests
import os
from tqdm import tqdm

from pathlib import Path
if Path.cwd().name == "src":
    os.chdir("..")


road_counties = {

    'Travis':     '48453',
    'Williamson': '48491',
    'Hays':       '48209',
    'Bastrop':    '48021',
    'Caldwell':   '48055',

    'Burnet':     '48053',
    'Milam':      '48331',
    'Fayette':    '48149',
    'Bell':       '48027',
    'Lee':        '48287',
    'Guadalupe':  '48187',
    'Comal':      '48091',
    'Gonzales':   '48177',
    'Blanco':     '48031',
    'Lavaca':     '48285',
    'Bexar':      '48029',
    'Burleson':   '48051',
    'Lampasas':   '48281',
    'Llano':      '48299',
    'Falls':      '48145',
    'Colorado':   '48089',
}
roads_dir_path = Path('data/raw/Roads/')
roads_dir_path.mkdir(parents=True, exist_ok=True)

def download_url(url):
    filename = url.split('/')[-1]
    road_path = roads_dir_path / filename
    if road_path.exists():
        return
    with requests.get(url, stream=True) as response:
        response.raise_for_status()
        part_path = roads_dir_path / (filename + '.part')
        with open(part_path, 'wb') as file:
            for chunk in response.iter_content(chunk_size=8192):
                file.write(chunk)
        part_path.rename(road_path)

for name, geoid in tqdm(road_counties.items()):
    download_url(f'https://www2.census.gov/geo/tiger/TIGER2007FE/48_TEXAS/{geoid}_{name}/fe_2007_{geoid}_edges.zip')
    for year in [2008, 2009]:
        download_url(f'https://www2.census.gov/geo/tiger/TIGER{year}/48_TEXAS/{geoid}_{name}_County/tl_{year}_{geoid}_edges.zip')
    for year in [2010, 2015, 2020, 2025]:
        download_url(f'https://www2.census.gov/geo/tiger/TIGER{year}/ROADS/tl_{year}_{geoid}_roads.zip')


