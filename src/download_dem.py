import requests
import os
from tqdm import tqdm

from pathlib import Path
if Path.cwd().name == "src":
    os.chdir("..")

dem_urls_path = 'data/sources/dem_urls.txt'
dem_dir_path = Path('data/raw/DEM/')

url_list = []
with open(dem_urls_path, 'r') as file:
    for line in file:
        url = line.strip()
        if url:
            url_list.append(url)

dem_dir_path.mkdir(parents=True, exist_ok=True)

for url in tqdm(url_list):
    filename = url.split('/')[-1]
    dem_path = dem_dir_path / filename
    if dem_path.exists():
        continue
    with requests.get(url, stream=True) as response:
        response.raise_for_status()
        part_path = dem_dir_path / (filename + '.part')
        with open(part_path, 'wb') as file:
            for chunk in response.iter_content(chunk_size=8192):
                file.write(chunk)
        part_path.rename(dem_path)