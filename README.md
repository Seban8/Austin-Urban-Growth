# Austin-Urban-Growth
Predicting urban expansion in Greater Austin, TX using Annual NLCD land cover data and machine learning (Logistic Regression, XGBoost, Spatial CNN).

**Team:** Xavier Leffler, Sebastian Smith, Prateek Oblum

## Setup

Requires [conda](https://docs.conda.io/) (Anaconda or Miniconda).

```bash
git clone https://github.com/Seban8/Austin-Urban-Growth.git
cd Austin-Urban-Growth
conda env create -f environment.yml
conda activate austin-growth
```

If `environment.yml` changes later, update your environment with:

```bash
conda env update -f environment.yml --prune
```

## Project structure

```
data/raw/          Downloaded source data (not tracked by git)
data/processed/    Aligned grids and feature tables (not tracked by git)
src/               Reusable Python code (downloads, preprocessing, models)
notebooks/         Exploration and figures
outputs/figures/   Maps and plots
outputs/models/    Trained model files (not tracked by git)
```

Data files are too large for GitHub. See [data/README.md](data/README.md) for how to download each source.

## Reproducible modeling pipeline

After running notebooks 02–04 to create the aligned layers and training tables:

```bash
python src/build_forecast_table.py
python src/run_tabular_models.py
```

The first command creates the unlabeled 2025 feature table. The second trains
Logistic Regression and XGBoost using 2007–2015 windows, evaluates on 2015–2020
and 2020–2025, and writes metrics to `outputs/models/model_results.csv` plus
2025–2030 forecast probabilities when the forecast table is available.

The Spatial CNN is run interactively from `notebooks/08_spatial_cnn.ipynb`. It
uses lazy 11×11 raster patches, weighted binary loss for rare development, the
same temporal splits, and saves its weights and metrics under `outputs/models/`.
