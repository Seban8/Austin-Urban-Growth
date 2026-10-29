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

Data files are too large for GitHub. They are recreated by running the download scripts in `src/`.

## Workflow

1. `git pull` before you start working.
2. Make changes and commit small, clear steps (e.g. "Add NLCD download script").
3. `git push` when done.
