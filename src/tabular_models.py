"""Reusable tabular models for the Austin urban-growth experiment.

The notebooks are useful for exploration, but this module is the reproducible
modeling layer.  It keeps the temporal split explicit and makes sure that
feature encoding/scaling is learned from the training windows only.
"""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler


FEATURES = [
    "land_cover",
    "elevation",
    "slope",
    "dist_road_major",
    "dist_road_all",
    "pop_density",
    "dev_share_small",
    "dev_share_large",
]
NUMERIC_FEATURES = [feature for feature in FEATURES if feature != "land_cover"]
TRAIN_YEARS = (2007, 2008, 2009, 2010)
VALIDATION_YEAR = 2015
TEST_YEAR = 2020


def load_tables(table_dir: str | Path = "data/processed/tables") -> dict[str, pd.DataFrame]:
    """Load the existing temporal tables using the project split."""

    table_dir = Path(table_dir)
    tables = {
        "train": pd.concat(
            [pd.read_parquet(table_dir / f"table_{year}.parquet") for year in TRAIN_YEARS],
            ignore_index=True,
        ),
        "validation": pd.read_parquet(table_dir / f"table_{VALIDATION_YEAR}.parquet"),
        "test": pd.read_parquet(table_dir / f"table_{TEST_YEAR}.parquet"),
    }
    forecast_path = table_dir / "table_2025.parquet"
    if forecast_path.exists():
        tables["forecast"] = pd.read_parquet(forecast_path)
    return tables


def encode_features(
    table: pd.DataFrame,
    columns: pd.Index | None = None,
) -> pd.DataFrame:
    """One-hot encode land cover and align columns to the training schema."""

    missing = sorted(set(FEATURES) - set(table.columns))
    if missing:
        raise ValueError(f"Missing model features: {missing}")
    encoded = pd.get_dummies(table[FEATURES], columns=["land_cover"], prefix="lc", dtype=np.float32)
    if columns is not None:
        encoded = encoded.reindex(columns=columns, fill_value=0)
    return encoded


class FeatureTransformer:
    """Training-fitted feature encoding and scaling for Logistic Regression."""

    def __init__(self) -> None:
        self.columns: pd.Index | None = None
        self.scaler = StandardScaler()

    def fit(self, table: pd.DataFrame) -> "FeatureTransformer":
        encoded = encode_features(table)
        self.columns = encoded.columns
        self.scaler.fit(encoded[NUMERIC_FEATURES])
        return self

    def transform(self, table: pd.DataFrame, *, scale_numeric: bool) -> pd.DataFrame:
        if self.columns is None:
            raise RuntimeError("FeatureTransformer must be fitted before transform")
        encoded = encode_features(table, self.columns).copy()
        if scale_numeric:
            encoded[NUMERIC_FEATURES] = self.scaler.transform(encoded[NUMERIC_FEATURES])
        return encoded


def choose_threshold(y_true: pd.Series, probabilities: np.ndarray) -> float:
    """Choose a validation-only threshold that maximizes F1."""

    thresholds = np.unique(np.quantile(probabilities, np.linspace(0.01, 0.99, 99)))
    scores = [f1_score(y_true, probabilities >= threshold, zero_division=0) for threshold in thresholds]
    return float(thresholds[int(np.argmax(scores))])


def evaluate(
    y_true: pd.Series,
    probabilities: np.ndarray,
    threshold: float,
) -> dict[str, float]:
    """Calculate ranking and threshold metrics for a binary growth model."""

    predictions = probabilities >= threshold
    return {
        "precision": float(precision_score(y_true, predictions, zero_division=0)),
        "recall": float(recall_score(y_true, predictions, zero_division=0)),
        "f1": float(f1_score(y_true, predictions, zero_division=0)),
        "pr_auc": float(average_precision_score(y_true, probabilities)),
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
        "threshold": float(threshold),
        "positive_rate": float(predictions.mean()),
    }


def train_models(tables: dict[str, pd.DataFrame]) -> tuple[dict[str, Any], pd.DataFrame]:
    """Train Logistic Regression and XGBoost and score validation/test data.

    The validation set determines the classification threshold.  The test set
    is scored with that frozen threshold and is never used for model choices.
    """

    transformer = FeatureTransformer().fit(tables["train"])
    x_train_lr = transformer.transform(tables["train"], scale_numeric=True)
    x_val_lr = transformer.transform(tables["validation"], scale_numeric=True)
    x_test_lr = transformer.transform(tables["test"], scale_numeric=True)
    x_train_tree = transformer.transform(tables["train"], scale_numeric=False)
    x_val_tree = transformer.transform(tables["validation"], scale_numeric=False)
    x_test_tree = transformer.transform(tables["test"], scale_numeric=False)

    models: dict[str, Any] = {"transformer": transformer, "thresholds": {}}
    results: list[dict[str, Any]] = []

    logistic = LogisticRegression(class_weight="balanced", max_iter=1000, n_jobs=-1)
    logistic.fit(x_train_lr, tables["train"]["target"])
    val_prob = logistic.predict_proba(x_val_lr)[:, 1]
    threshold = choose_threshold(tables["validation"]["target"], val_prob)
    models["thresholds"]["logistic_regression"] = threshold
    models["logistic_regression"] = logistic
    for split, y, x in [
        ("validation", tables["validation"]["target"], x_val_lr),
        ("test", tables["test"]["target"], x_test_lr),
    ]:
        results.append({"model": "logistic_regression", "split": split, **evaluate(y, logistic.predict_proba(x)[:, 1], threshold)})

    try:
        from xgboost import XGBClassifier
    except ImportError as exc:  # pragma: no cover - depends on the conda environment
        raise ImportError("XGBoost is required for the model comparison") from exc

    xgb = XGBClassifier(
        n_estimators=400,
        max_depth=6,
        learning_rate=0.08,
        subsample=0.8,
        colsample_bytree=0.8,
        objective="binary:logistic",
        eval_metric="aucpr",
        tree_method="hist",
        n_jobs=-1,
        random_state=42,
    )
    xgb.fit(x_train_tree, tables["train"]["target"])
    val_prob = xgb.predict_proba(x_val_tree)[:, 1]
    threshold = choose_threshold(tables["validation"]["target"], val_prob)
    models["thresholds"]["xgboost"] = threshold
    models["xgboost"] = xgb
    for split, y, x in [
        ("validation", tables["validation"]["target"], x_val_tree),
        ("test", tables["test"]["target"], x_test_tree),
    ]:
        results.append({"model": "xgboost", "split": split, **evaluate(y, xgb.predict_proba(x)[:, 1], threshold)})

    return models, pd.DataFrame(results)


def forecast_probabilities(
    model: Any,
    transformer: FeatureTransformer,
    forecast_table: pd.DataFrame,
    model_name: str,
) -> pd.DataFrame:
    """Predict 2025–2030 growth probabilities while preserving grid coordinates."""

    scale_numeric = model_name == "logistic_regression"
    features = transformer.transform(forecast_table, scale_numeric=scale_numeric)
    output = forecast_table[[column for column in ("row", "col") if column in forecast_table]].copy()
    output["probability"] = model.predict_proba(features)[:, 1]
    output["start_year"] = 2025
    return output


def save_artifacts(
    models: dict[str, Any],
    results: pd.DataFrame,
    output_dir: str | Path = "outputs/models",
) -> None:
    """Persist models and metrics for later mapping and reporting."""

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "logistic_regression.pkl").open("wb") as file:
        pickle.dump(
            {
                "model": models["logistic_regression"],
                "transformer": models["transformer"],
                "threshold": models["thresholds"]["logistic_regression"],
            },
            file,
        )
    with (output_dir / "xgboost.pkl").open("wb") as file:
        pickle.dump(
            {
                "model": models["xgboost"],
                "transformer": models["transformer"],
                "threshold": models["thresholds"]["xgboost"],
            },
            file,
        )
    results.to_csv(output_dir / "model_results.csv", index=False)
