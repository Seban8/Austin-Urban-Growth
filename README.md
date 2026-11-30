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

## Approach

The question: **which undeveloped 30 m cells become developed within 5 years?**

- **Target:** a cell that is undeveloped (not NLCD classes 21–24, not water) at the start year
  and developed 5 years later. Only cells inside the 5 counties (Travis, Williamson, Hays,
  Bastrop, Caldwell) get a label.
- **Features**, all from the start year: land cover, elevation, slope, distance to the nearest
  major road and to any road, population density, and the share of developed cells within
  150 m and within 2 km.
- **Time split:** train on 2007→2012, 2008→2013, 2009→2014 and 2010→2015; validate on 2015→2020;
  test once on 2020→2025; forecast 2025→2030.
- **Training data:** a random sample of 1 million eligible cells per window (about 1 in 10),
  keeping the real growth rate of about 2%.
- **Scores:** PR AUC (average precision) is the main score, because only about 2–3% of cells
  develop and accuracy is meaningless. Random guessing scores the growth rate.

## Notebooks

Run them in order; each one reads the files made by the ones before it.

| Notebook | What it does |
|---|---|
| `01_explore_nlcd` | Land cover exploration and the study-area mask |
| `02_align_layers` | DEM, roads and population density on the NLCD grid |
| `03_features` | Slope and distance to roads |
| `04_training_tables` | Targets and the sampled training tables (`data/processed/tables/`) |
| `05_models` | Logistic Regression step by step: preparation, scaling, scores, coefficients |
| `05_model_comparison` | Logistic Regression and XGBoost with `src/tabular_models.py`: scores, test predictions and the 2025→2030 forecast (run `src/build_forecast_table.py` first) |
| `06_ablation` | Logistic Regression without roads, terrain or developed share |
| `07_visualizations` | All report figures, saved to `outputs/figures/` |
| `08_spatial_cnn` | Spatial CNN on 11 × 11-cell patches (`src/spatial_cnn.py`), compared with Logistic Regression and XGBoost on the same cells |

The same models can also be run from the terminal after notebooks 02–04:

```bash
python src/build_forecast_table.py
python src/run_tabular_models.py
```

The first command builds the 2025 table of every undeveloped cell for the forecast. The second
trains both models and writes the scores, the trained models and the forecast probabilities to
`outputs/models/`. Notebook `05_model_comparison` does the same but writes its results to
`outputs/` (`model_results.csv`, `test_predictions.parquet`, `*_forecast_2025_2030.parquet`),
which is where `07_visualizations` reads them.

## Results

### Model scores

| Model | PR AUC, validation 2015→2020 | PR AUC, test 2020→2025 | ROC AUC, test |
|---|---|---|---|
| Random guessing | 0.022 | 0.032 | 0.50 |
| Logistic Regression | 0.156 | 0.197 | 0.858 |
| **XGBoost** | **0.215** | **0.247** | **0.869** |

XGBoost is the best model: on the test period it is about 8 times better than random guessing.
At the threshold chosen on validation (0.13), 28% of the cells it flags actually developed, and
it finds 31% of all new development.

![Model scores](outputs/figures/fig03_model_scores.png)

### Spatial CNN

The CNN sees an 11 × 11-cell patch (330 m) around each cell, with 15 channels (land cover groups,
terrain, roads, population, developed share), and learns spatial patterns itself. It was trained
on 400,000 patches, a tenth of XGBoost's training data. All three models were scored on the same
150,000 test cells (`notebooks/08_spatial_cnn.ipynb`, `outputs/cnn_comparison.csv`):

| Model | PR AUC, test | ROC AUC, test | F1, test |
|---|---|---|---|
| Logistic Regression | 0.201 | 0.861 | 0.274 |
| XGBoost | 0.249 | 0.873 | 0.285 |
| Spatial CNN | 0.251 | 0.861 | 0.305 |

The CNN ties with XGBoost on PR AUC and has the best F1, with a tenth of the data, but a lower
ROC AUC. Seeing the neighborhood directly gives about the same information as the hand-made
developed-share features. It underestimates the amount of growth even more than XGBoost, so
XGBoost is used for the forecast.

### What drives growth

- **Existing development nearby is by far the strongest signal.** The developed share within
  2 km and within 150 m make up 63% of what XGBoost relies on, and removing them costs Logistic
  Regression a third of its PR AUC. Removing roads or terrain changes almost nothing.
- Growth is also more likely close to major roads and on flat land, and least likely in woody
  wetlands (floodplains).

### How well it predicts (test period 2020→2025)

- In 600 m blocks, predicted and actual growth correlate with r = 0.53: the model finds the
  right areas.
- It underestimates **how much** develops: 31,696 sampled cells developed, while it expected
  20,341 (a factor of 1.56). It learned from 2007–2015, when about 1.8% of undeveloped land
  developed per 5 years; in 2020–2025 it was 3.2%.
- It gets growth at the edge of existing development right, but misses large new subdivisions
  built in open farmland away from existing development.

![Test period, actual vs predicted](outputs/figures/fig07_test_actual_vs_predicted.png)

### Forecast 2025→2030

Of the 8,430 km² still undeveloped in 2025, XGBoost expects about **197 km²** to be developed by
2030, or about **307 km²** if the faster 2020–2025 pace continues (275 km² developed in
2020–2025).

| County | Developed 2020→2025 | Forecast 2025→2030 | At the 2020–2025 pace |
|---|---|---|---|
| Williamson | 104 km² | 70 km² | 109 km² |
| Travis | 84 km² | 55 km² | 86 km² |
| Hays | 52 km² | 39 km² | 60 km² |
| Bastrop | 24 km² | 23 km² | 36 km² |
| Caldwell | 11 km² | 11 km² | 17 km² |
| **Total** | **275 km²** | **197 km²** | **307 km²** |

![Forecast 2025–2030](outputs/figures/fig10_forecast_likely_2030.png)

All figures are in [`outputs/figures/`](outputs/figures/), and the county table in
`outputs/forecast_by_county.csv`.

## Limitations

- **The amount of growth is underestimated**, because growth sped up after the training years.
  The forecast is therefore given as a range (model and at the recent pace).
- **Planned development is invisible to the model.** Large subdivisions are planned years ahead
  (zoning, plats, utility districts), but none of the features capture that.
- **Scores are per 30 m cell**, which is strict: flagging the field next to the one that was
  built on counts as both a miss and a false alarm.
- **The Spatial CNN uses less data.** Patches take a lot of memory (700,000 patches are about
  2.5 GB), so it was trained on 400,000 cells instead of 4 million, with little tuning.

## Future work

- Train the Spatial CNN on more data and larger patches, and try combining it with XGBoost.
- Overlay the forecast on the Edwards Aquifer recharge and contributing zones (TCEQ) to estimate
  how much predicted growth falls on environmentally sensitive land.
- Overlay the forecast on CapMetro transit stops to estimate how much predicted growth lies
  beyond walking distance of transit.
- Add features for planned development (zoning, permits, utility districts) and recalibrate the
  probabilities to the recent growth rate.
