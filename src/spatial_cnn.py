"""Spatial CNN training utilities for the Austin growth experiment.

The dataset reads patches lazily from the aligned rasters, so the notebook
does not need to materialize millions of image patches in memory.
"""

from __future__ import annotations

import glob
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import torch
from scipy.ndimage import uniform_filter
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score
from torch import nn
from torch.utils.data import DataLoader, Dataset


CHANNEL_NAMES = [
    "land_cover",
    "elevation",
    "slope",
    "dist_road_major",
    "dist_road_all",
    "pop_density",
    "dev_share_small",
    "dev_share_large",
]
DEV = [21, 22, 23, 24]


def _nlcd_path(year: int) -> str:
    matches = glob.glob(f"data/raw/NLCD/*LndCov_{year}_*.tiff")
    if not matches:
        raise FileNotFoundError(f"No NLCD raster found for {year}")
    return matches[0]


def _read(path: str | Path) -> np.ndarray:
    with rasterio.open(path) as source:
        return source.read(1).astype(np.float32)


def _population_year(start_year: int) -> int:
    return 2000 if start_year < 2010 else start_year


def load_feature_stack(start_year: int) -> np.ndarray:
    """Return an 8-channel feature stack for one start year."""

    land_cover = _read(_nlcd_path(start_year))
    developed = np.isin(land_cover, DEV).astype(np.float32)
    with np.errstate(invalid="ignore"):
        small = uniform_filter(developed, size=5, mode="constant")
        large = uniform_filter(developed, size=67, mode="constant")
    stack = np.stack(
        [
            land_cover / 100.0,
            _read("data/processed/dem_30m.tif") / 1000.0,
            _read("data/processed/slope_30m.tif") / 30.0,
            _read(f"data/processed/road_dis/roads_dis_major_{start_year}.tif") / 10000.0,
            _read(f"data/processed/road_dis/roads_dis_all_{start_year}.tif") / 5000.0,
            _read(f"data/processed/population_density/pop_density_{_population_year(start_year)}.tif") / 10000.0,
            small,
            large,
        ],
        axis=0,
    )
    return np.nan_to_num(stack, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


class FeatureStackCache:
    """Bounded cache for year-specific rasters.

    A full eight-channel Austin stack is large. Keeping one stack at a time
    avoids loading all training, validation, and test years simultaneously.
    """

    def __init__(self, max_items: int = 1) -> None:
        self.max_items = max_items
        self._items: OrderedDict[int, np.ndarray] = OrderedDict()

    def get(self, year: int) -> np.ndarray:
        year = int(year)
        if year not in self._items:
            self._items[year] = load_feature_stack(year)
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)
        else:
            self._items.move_to_end(year)
        return self._items[year]


class RasterPatchDataset(Dataset):
    """Lazily extract centered patches from year-specific feature stacks."""

    def __init__(
        self,
        table: pd.DataFrame,
        stacks: dict[int, np.ndarray] | FeatureStackCache,
        patch_size: int = 11,
        max_rows: int | None = 100_000,
        seed: int = 42,
    ) -> None:
        if patch_size % 2 == 0:
            raise ValueError("patch_size must be odd")
        required = {"start_year", "row", "col"}
        missing = required - set(table.columns)
        if missing:
            raise ValueError(f"Missing patch coordinates: {sorted(missing)}")
        table = table.reset_index(drop=True)
        if max_rows is not None and len(table) > max_rows:
            table = table.sample(max_rows, random_state=seed).reset_index(drop=True)
        self.table = table
        self.stacks = stacks
        self.radius = patch_size // 2
        self.has_target = "target" in table.columns

    def __len__(self) -> int:
        return len(self.table)

    def __getitem__(self, index: int):
        row = self.table.iloc[index]
        if isinstance(self.stacks, FeatureStackCache):
            stack = self.stacks.get(int(row.start_year))
        else:
            stack = self.stacks[int(row.start_year)]
        r, c = int(row.row), int(row.col)
        r0, r1 = max(0, r - self.radius), min(stack.shape[1], r + self.radius + 1)
        c0, c1 = max(0, c - self.radius), min(stack.shape[2], c + self.radius + 1)
        patch = np.zeros((stack.shape[0], self.radius * 2 + 1, self.radius * 2 + 1), dtype=np.float32)
        patch_r0 = self.radius - (r - r0)
        patch_c0 = self.radius - (c - c0)
        patch[:, patch_r0 : patch_r0 + r1 - r0, patch_c0 : patch_c0 + c1 - c0] = stack[:, r0:r1, c0:c1]
        features = torch.from_numpy(patch)
        if self.has_target:
            return features, torch.tensor(float(row.target), dtype=torch.float32)
        return features


class SpatialCNN(nn.Module):
    def __init__(self, channels: int = len(CHANNEL_NAMES)) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(channels, 32, kernel_size=3, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(),
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(),
            nn.AdaptiveAvgPool2d(1),
            nn.Flatten(),
            nn.Linear(64, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(1)


def _predict(model, loader, device):
    model.eval()
    probabilities, labels = [], []
    with torch.no_grad():
        for batch in loader:
            x, y = batch
            probabilities.append(torch.sigmoid(model(x.to(device))).cpu().numpy())
            labels.append(y.numpy())
    return np.concatenate(probabilities), np.concatenate(labels)


def choose_threshold(y_true: np.ndarray, probabilities: np.ndarray) -> float:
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


def train_spatial_cnn(
    train_table: pd.DataFrame,
    validation_table: pd.DataFrame,
    test_table: pd.DataFrame,
    *,
    patch_size: int = 11,
    max_rows_per_split: int = 100_000,
    epochs: int = 5,
    batch_size: int = 256,
    learning_rate: float = 1e-3,
    device: str | None = None,
):
    """Train the CNN and return the model, metrics, and loaded stacks."""

    years = sorted({int(y) for table in (train_table, validation_table, test_table) for y in table.start_year.unique()})
    # All datasets share a one-item cache. This prevents six full raster stacks
    # from remaining in memory at once while preserving lazy patch extraction.
    stack_cache = FeatureStackCache(max_items=1)
    train_ds = RasterPatchDataset(train_table, stack_cache, patch_size, max_rows_per_split)
    val_ds = RasterPatchDataset(validation_table, stack_cache, patch_size, max_rows_per_split)
    test_ds = RasterPatchDataset(test_table, stack_cache, patch_size, max_rows_per_split)
    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size)
    test_loader = DataLoader(test_ds, batch_size=batch_size)

    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    model = SpatialCNN().to(device)
    positive = float(train_table.target.sum())
    negative = float(len(train_table) - positive)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(negative / max(positive, 1), device=device))
    optimizer = torch.optim.Adam(model.parameters(), lr=learning_rate)
    history = []
    for epoch in range(epochs):
        model.train()
        losses = []
        for x, y in train_loader:
            optimizer.zero_grad()
            loss = loss_fn(model(x.to(device)), y.to(device))
            loss.backward()
            optimizer.step()
            losses.append(float(loss.item()))
        val_prob, val_y = _predict(model, val_loader, device)
        history.append({"epoch": epoch + 1, "loss": float(np.mean(losses)), "val_pr_auc": average_precision_score(val_y, val_prob)})

    val_prob, val_y = _predict(model, val_loader, device)
    test_prob, test_y = _predict(model, test_loader, device)
    threshold = choose_threshold(val_y, val_prob)
    metrics = pd.DataFrame([
        {"model": "spatial_cnn", "split": "validation", **evaluate(val_y, val_prob, threshold)},
        {"model": "spatial_cnn", "split": "test", **evaluate(test_y, test_prob, threshold)},
    ])
    return model, metrics, pd.DataFrame(history), stack_cache, threshold


def predict_forecast(model, forecast_table: pd.DataFrame, stacks: dict[int, np.ndarray] | FeatureStackCache, *, patch_size: int = 11, batch_size: int = 256, device: str | None = None) -> pd.DataFrame:
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    dataset = RasterPatchDataset(forecast_table, stacks, patch_size, max_rows=None)
    loader = DataLoader(dataset, batch_size=batch_size)
    model = model.to(device)
    model.eval()
    probabilities = []
    with torch.no_grad():
        for x in loader:
            probabilities.append(torch.sigmoid(model(x.to(device))).cpu().numpy())
    output = forecast_table[["row", "col"]].copy()
    output["probability"] = np.concatenate(probabilities)
    output["start_year"] = 2025
    return output
