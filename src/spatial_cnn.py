"""Spatial CNN for the Austin urban-growth experiment.

Each example is a patch of 11 x 11 cells (330 m) centred on one sampled cell, with
15 channels, all from the start year of the window:

* 8 land cover groups as 0/1 layers (developed, water, forest, shrub, grassland,
  agriculture, wetland, barren), so land cover is treated as a category, not a number
* elevation and slope
* log distance to the nearest major road and to any road
* log population density
* developed share within 150 m and within 2 km

The CNN predicts whether the centre cell is developed 5 years later.

Patches are cut out once per year, one raster layer at a time, and kept in memory
as float16. Training then never re-reads the rasters. Inputs are standardised with
means and standard deviations from the training patches only.
"""

from __future__ import annotations

import glob

import numpy as np
import pandas as pd
import rasterio
import torch
from scipy.ndimage import uniform_filter
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score
from torch import nn


DEV = [21, 22, 23, 24]
LAND_COVER_GROUPS = {
    "developed": [21, 22, 23, 24],
    "water": [11],
    "forest": [41, 42, 43],
    "shrub": [52],
    "grassland": [71],
    "agriculture": [81, 82],
    "wetland": [90, 95],
    "barren": [31],
}
CHANNEL_NAMES = [f"lc_{group}" for group in LAND_COVER_GROUPS] + [
    "elevation",
    "slope",
    "log_dist_road_major",
    "log_dist_road_all",
    "log_pop_density",
    "dev_share_small",
    "dev_share_large",
]


def _nlcd_path(year: int) -> str:
    matches = glob.glob(f"data/raw/NLCD/*LndCov_{year}_*.tiff")
    if not matches:
        raise FileNotFoundError(f"No NLCD raster found for {year}")
    return matches[0]


def _read(path: str) -> np.ndarray:
    with rasterio.open(path) as source:
        return source.read(1)


def _population_year(start_year: int) -> int:
    """Newest population known at the start year (2000, 2010, 2015 or 2020)."""
    if start_year < 2010:
        return 2000
    return min(start_year, 2020)


def year_layers(year: int):
    """Yield (name, 2-D float32 layer) for every channel of one start year, one at a time."""
    land_cover = _read(_nlcd_path(year))
    for group, codes in LAND_COVER_GROUPS.items():
        yield f"lc_{group}", np.isin(land_cover, codes).astype(np.float32)
    developed = np.isin(land_cover, DEV).astype(np.float32)
    del land_cover

    yield "elevation", _read("data/processed/dem_30m.tif").astype(np.float32)
    yield "slope", _read("data/processed/slope_30m.tif").astype(np.float32)
    for kind in ("major", "all"):
        distance = _read(f"data/processed/road_dis/roads_dis_{kind}_{year}.tif").astype(np.float32)
        yield f"log_dist_road_{kind}", np.log1p(distance)
    population = _read(f"data/processed/population_density/pop_density_{_population_year(year)}.tif")
    yield "log_pop_density", np.log1p(population.astype(np.float32))
    yield "dev_share_small", uniform_filter(developed, size=5, mode="constant")
    yield "dev_share_large", uniform_filter(developed, size=67, mode="constant")


def _cut(layer: np.ndarray, rows: np.ndarray, cols: np.ndarray, radius: int, chunk: int = 50_000) -> np.ndarray:
    """Cut a (2r+1) x (2r+1) window around every (row, col) out of one layer, as float16."""
    if rows.min() < radius or cols.min() < radius or rows.max() >= layer.shape[0] - radius or cols.max() >= layer.shape[1] - radius:
        raise ValueError("A patch would reach past the edge of the grid")
    offsets = np.arange(-radius, radius + 1)
    out = np.empty((len(rows), 2 * radius + 1, 2 * radius + 1), dtype=np.float16)
    for start in range(0, len(rows), chunk):
        r = rows[start:start + chunk, None, None] + offsets[None, :, None]
        c = cols[start:start + chunk, None, None] + offsets[None, None, :]
        out[start:start + chunk] = layer[r, c]
    return out


def extract_patches(table: pd.DataFrame, patch_size: int = 11) -> np.ndarray:
    """Patches for every row of `table` (needs start_year, row, col), in the same order.

    Returns a float16 array of shape (rows, channels, patch_size, patch_size). Each year's
    rasters are read once, one layer at a time, to keep memory low.
    """
    if patch_size % 2 == 0:
        raise ValueError("patch_size must be odd")
    radius = patch_size // 2
    patches = np.empty((len(table), len(CHANNEL_NAMES), patch_size, patch_size), dtype=np.float16)
    all_rows = table["row"].to_numpy()
    all_cols = table["col"].to_numpy()
    for year, index in table.groupby("start_year").indices.items():
        rows, cols = all_rows[index], all_cols[index]
        for k, (name, layer) in enumerate(year_layers(int(year))):
            assert name == CHANNEL_NAMES[k]
            patches[index, k] = _cut(layer, rows, cols, radius)
            del layer
    return patches


def channel_stats(patches: np.ndarray, sample: int = 50_000, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Mean and standard deviation of every channel, from (a sample of) the training patches."""
    rng = np.random.default_rng(seed)
    index = np.sort(rng.choice(len(patches), size=min(sample, len(patches)), replace=False))
    values = patches[index].astype(np.float32)
    mean = np.nanmean(values, axis=(0, 2, 3))
    std = np.nanstd(values, axis=(0, 2, 3))
    std[std == 0] = 1.0
    return mean.astype(np.float32), std.astype(np.float32)


class SpatialCNN(nn.Module):
    """Small CNN: three convolution layers look at the patch, and the centre cell's own
    15 values are added before the final layers (so the model never loses them)."""

    def __init__(self, channels: int = len(CHANNEL_NAMES)) -> None:
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv2d(channels, 32, kernel_size=3, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(),
            nn.Conv2d(32, 32, kernel_size=3, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(),
            nn.AdaptiveAvgPool2d(1),
            nn.Flatten(),
        )
        self.head = nn.Sequential(
            nn.Linear(64 + channels, 64),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(64, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        centre = x[:, :, x.shape[2] // 2, x.shape[3] // 2]
        return self.head(torch.cat([self.conv(x), centre], dim=1)).squeeze(1)


def default_device() -> str:
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def _to_tensor(batch: np.ndarray, mean: torch.Tensor, std: torch.Tensor, device: str) -> torch.Tensor:
    x = torch.from_numpy(batch.astype(np.float32)).to(device)
    return torch.nan_to_num((x - mean) / std, nan=0.0)


@torch.no_grad()
def predict(model: nn.Module, patches: np.ndarray, norm: dict, device: str | None = None, batch_size: int = 4096) -> np.ndarray:
    """Probability of development for every patch."""
    device = device or default_device()
    mean = torch.tensor(norm["mean"], device=device).view(1, -1, 1, 1)
    std = torch.tensor(norm["std"], device=device).view(1, -1, 1, 1)
    model.eval()
    out = []
    for start in range(0, len(patches), batch_size):
        x = _to_tensor(patches[start:start + batch_size], mean, std, device)
        out.append(torch.sigmoid(model(x)).float().cpu().numpy())
    return np.concatenate(out)


def train_spatial_cnn(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_val: np.ndarray,
    y_val: np.ndarray,
    *,
    epochs: int = 10,
    patience: int = 2,
    batch_size: int = 512,
    learning_rate: float = 1e-3,
    seed: int = 42,
    device: str | None = None,
    log=print,
):
    """Train on the training patches and keep the epoch with the best validation PR AUC.

    No class weights, so the probabilities stay close to real chances (like XGBoost).
    Returns the model (best epoch), the normalisation constants and the training history.
    """
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    device = device or default_device()
    mean, std = channel_stats(x_train, seed=seed)
    norm = {"mean": mean, "std": std}
    mean_t = torch.tensor(mean, device=device).view(1, -1, 1, 1)
    std_t = torch.tensor(std, device=device).view(1, -1, 1, 1)
    y_train = np.asarray(y_train, dtype=np.float32)

    model = SpatialCNN(x_train.shape[1]).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=learning_rate, weight_decay=1e-4)
    loss_fn = nn.BCEWithLogitsLoss()

    history = []
    best_ap, best_epoch, best_state = -1.0, 0, None
    for epoch in range(1, epochs + 1):
        model.train()
        order = rng.permutation(len(x_train))
        total, batches = 0.0, 0
        for start in range(0, len(order), batch_size):
            index = np.sort(order[start:start + batch_size])
            x = _to_tensor(x_train[index], mean_t, std_t, device)
            y = torch.from_numpy(y_train[index]).to(device)
            optimizer.zero_grad()
            loss = loss_fn(model(x), y)
            loss.backward()
            optimizer.step()
            total += float(loss.detach())
            batches += 1
        val_prob = predict(model, x_val, norm, device)
        val_ap = average_precision_score(y_val, val_prob)
        history.append({"epoch": epoch, "train_loss": total / batches, "val_pr_auc": val_ap})
        log(f"epoch {epoch}: train loss {total / batches:.4f}, validation PR AUC {val_ap:.4f}")
        if val_ap > best_ap:
            best_ap, best_epoch = val_ap, epoch
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        elif epoch - best_epoch >= patience:
            log(f"no improvement for {patience} epochs; keeping epoch {best_epoch}")
            break

    model.load_state_dict(best_state)
    return model, norm, pd.DataFrame(history)


def choose_threshold(y_true: np.ndarray, probabilities: np.ndarray) -> float:
    """Threshold with the best F1 on validation (same rule as the tabular models)."""
    thresholds = np.unique(np.quantile(probabilities, np.linspace(0.01, 0.99, 99)))
    scores = [f1_score(y_true, probabilities >= threshold, zero_division=0) for threshold in thresholds]
    return float(thresholds[int(np.argmax(scores))])


def evaluate(y_true: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict[str, float]:
    predictions = probabilities >= threshold
    return {
        "precision": float(precision_score(y_true, predictions, zero_division=0)),
        "recall": float(recall_score(y_true, predictions, zero_division=0)),
        "f1": float(f1_score(y_true, predictions, zero_division=0)),
        "pr_auc": float(average_precision_score(y_true, probabilities)),
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
        "threshold": float(threshold),
    }


def predict_forecast(model: nn.Module, norm: dict, forecast_table: pd.DataFrame, *, patch_size: int = 11,
                     chunk: int = 100_000, device: str | None = None) -> pd.DataFrame:
    """Probabilities for every row of the 2025 forecast table, in chunks to keep memory low."""
    device = device or default_device()
    radius = patch_size // 2
    year = int(forecast_table["start_year"].iloc[0])
    layers = [layer.astype(np.float16) for _, layer in year_layers(year)]
    stack = np.stack(layers)
    del layers
    offsets = np.arange(-radius, radius + 1)
    rows = forecast_table["row"].to_numpy()
    cols = forecast_table["col"].to_numpy()
    probabilities = []
    for start in range(0, len(rows), chunk):
        r = rows[start:start + chunk, None, None] + offsets[None, :, None]
        c = cols[start:start + chunk, None, None] + offsets[None, None, :]
        patches = np.ascontiguousarray(stack[:, r, c].transpose(1, 0, 2, 3))
        probabilities.append(predict(model, patches, norm, device))
    output = forecast_table[["row", "col"]].copy()
    output["probability"] = np.concatenate(probabilities)
    output["start_year"] = year
    return output
