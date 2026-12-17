"""Train and evaluate per-asset-type predictive maintenance models.

For each asset type (chiller, pump, ahu), splits data by asset holdout (01 & 02
for training, 03 for testing) after removing `data_issue != 'none'` rows,
compares RandomForest vs HistGradientBoosting, selects the best model per task,
and persists model bundles + metrics.json + healthy baselines.
"""

from __future__ import annotations

import json
import os

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "4")

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    mean_absolute_error,
    r2_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline

from ml.config import ARTIFACTS_DIR, ASSET_TYPES, DATA_DIR, HOLDOUT_ASSETS, SENSOR_COLUMNS


def _build_classifiers() -> dict[str, Pipeline]:
    return {
        "random_forest": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", RandomForestClassifier(
                n_estimators=100,
                max_depth=12,
                min_samples_leaf=3,
                class_weight="balanced_subsample",
                random_state=42,
                n_jobs=1,
            )),
        ]),
        "hist_gradient_boosting": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", HistGradientBoostingClassifier(
                max_iter=120,
                max_depth=8,
                learning_rate=0.07,
                random_state=42,
            )),
        ]),
    }


def _build_regressors() -> dict[str, Pipeline]:
    return {
        "random_forest": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", RandomForestRegressor(
                n_estimators=100,
                max_depth=12,
                min_samples_leaf=3,
                random_state=42,
                n_jobs=1,
            )),
        ]),
        "hist_gradient_boosting": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", HistGradientBoostingRegressor(
                max_iter=120,
                max_depth=8,
                learning_rate=0.07,
                random_state=42,
            )),
        ]),
    }


def _compute_healthy_baselines(df: pd.DataFrame, features: list[str]) -> dict[str, dict[str, float]]:
    healthy = df[df["is_fault"] == 0]
    baselines: dict[str, dict[str, float]] = {}
    for col in features:
        series = healthy[col].dropna()
        baselines[col] = {
            "mean": round(float(series.mean()), 4),
            "std": round(float(max(series.std(), 1e-6)), 4),
            "median": round(float(series.median()), 4),
            "p05": round(float(series.quantile(0.05)), 4),
            "p95": round(float(series.quantile(0.95)), 4),
        }
    return baselines


def train_asset_type(asset_type: str, data_dir: Path = DATA_DIR) -> tuple[dict[str, Any], dict[str, Any]]:
    csv_path = data_dir / f"{asset_type}_readings.csv"
    df = pd.read_csv(csv_path, parse_dates=["timestamp"])
    features = SENSOR_COLUMNS[asset_type]
    holdout_id = HOLDOUT_ASSETS[asset_type]

    # Train/evaluate only on valid sensor rows; missing/invalid are handled at ingestion
    clean_df = df[df["data_issue"] == "none"].copy()
    train_df = clean_df[clean_df["asset_id"] != holdout_id]
    test_df = clean_df[clean_df["asset_id"] == holdout_id]

    X_train, X_test = train_df[features], test_df[features]

    # 1. Binary failure within 7 days
    y_fail_train = train_df["failure_within_7d"].astype(int)
    y_fail_test = test_df["failure_within_7d"].astype(int)
    best_fail_name, best_fail_pipe, best_fail_metrics = "", None, {"roc_auc": -1.0}
    fail_candidates: dict[str, Any] = {}
    for name, pipe in _build_classifiers().items():
        pipe.fit(X_train, y_fail_train)
        prob = pipe.predict_proba(X_test)[:, 1]
        pred = (prob >= 0.5).astype(int)
        metrics = {
            "accuracy": round(float(accuracy_score(y_fail_test, pred)), 4),
            "f1": round(float(f1_score(y_fail_test, pred)), 4),
            "roc_auc": round(float(roc_auc_score(y_fail_test, prob)), 4),
        }
        fail_candidates[name] = metrics
        if metrics["roc_auc"] > best_fail_metrics["roc_auc"]:
            best_fail_name, best_fail_pipe, best_fail_metrics = name, pipe, metrics

    # 2. Multi-class fault diagnosis
    y_fault_train = train_df["fault_type"].astype(str)
    y_fault_test = test_df["fault_type"].astype(str)
    best_fault_name, best_fault_pipe, best_fault_metrics = "", None, {"macro_f1": -1.0}
    fault_candidates: dict[str, Any] = {}
    for name, pipe in _build_classifiers().items():
        pipe.fit(X_train, y_fault_train)
        pred = pipe.predict(X_test)
        metrics = {
            "accuracy": round(float(accuracy_score(y_fault_test, pred)), 4),
            "macro_f1": round(float(f1_score(y_fault_test, pred, average="macro")), 4),
        }
        fault_candidates[name] = metrics
        if metrics["macro_f1"] > best_fault_metrics["macro_f1"]:
            best_fault_name, best_fault_pipe, best_fault_metrics = name, pipe, metrics

    # 3. Health score (0-100) regression
    y_health_train = train_df["health_score"].astype(float)
    y_health_test = test_df["health_score"].astype(float)
    best_health_name, best_health_pipe, best_health_metrics = "", None, {"mae": 1e9}
    health_candidates: dict[str, Any] = {}
    for name, pipe in _build_regressors().items():
        pipe.fit(X_train, y_health_train)
        pred = np.clip(pipe.predict(X_test), 0.0, 100.0)
        metrics = {
            "mae": round(float(mean_absolute_error(y_health_test, pred)), 4),
            "r2": round(float(r2_score(y_health_test, pred)), 4),
        }
        health_candidates[name] = metrics
        if metrics["mae"] < best_health_metrics["mae"]:
            best_health_name, best_health_pipe, best_health_metrics = name, pipe, metrics

    # 4. Remaining Useful Life (hours) regression
    y_rul_train = train_df["rul_hours"].astype(float)
    y_rul_test = test_df["rul_hours"].astype(float)
    best_rul_name, best_rul_pipe, best_rul_metrics = "", None, {"mae": 1e9}
    rul_candidates: dict[str, Any] = {}
    for name, pipe in _build_regressors().items():
        pipe.fit(X_train, y_rul_train)
        pred = np.clip(pipe.predict(X_test), 0.0, 500.0)
        metrics = {
            "mae": round(float(mean_absolute_error(y_rul_test, pred)), 4),
            "r2": round(float(r2_score(y_rul_test, pred)), 4),
        }
        rul_candidates[name] = metrics
        if metrics["mae"] < best_rul_metrics["mae"]:
            best_rul_name, best_rul_pipe, best_rul_metrics = name, pipe, metrics

    baselines = _compute_healthy_baselines(train_df, features)

    bundle = {
        "asset_type": asset_type,
        "features": features,
        "baselines": baselines,
        "failure_model": best_fail_pipe,
        "fault_model": best_fault_pipe,
        "health_model": best_health_pipe,
        "rul_model": best_rul_pipe,
        "selected_models": {
            "failure_within_7d": best_fail_name,
            "fault_type": best_fault_name,
            "health_score": best_health_name,
            "rul_hours": best_rul_name,
        },
        "fault_classes": list(best_fault_pipe.classes_),
    }

    report = {
        "holdout_asset": holdout_id,
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "failure_within_7d": {"selected": best_fail_name, "metrics": best_fail_metrics, "candidates": fail_candidates},
        "fault_type": {"selected": best_fault_name, "metrics": best_fault_metrics, "candidates": fault_candidates},
        "health_score": {"selected": best_health_name, "metrics": best_health_metrics, "candidates": health_candidates},
        "rul_hours": {"selected": best_rul_name, "metrics": best_rul_metrics, "candidates": rul_candidates},
    }

    return bundle, report


def train_all(artifacts_dir: Path = ARTIFACTS_DIR, data_dir: Path = DATA_DIR) -> dict[str, Any]:
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "split_strategy": "asset_holdout (01, 02 -> train; 03 -> test)",
        "asset_types": {},
    }

    for asset_type in ASSET_TYPES:
        print(f"Training models for {asset_type}...", flush=True)
        bundle, report = train_asset_type(asset_type, data_dir=data_dir)
        out_path = artifacts_dir / f"{asset_type}_bundle.joblib"
        joblib.dump(bundle, out_path, compress=3)
        summary["asset_types"][asset_type] = report
        print(
            f"  [{asset_type}] fail_auc={report['failure_within_7d']['metrics']['roc_auc']} "
            f"fault_acc={report['fault_type']['metrics']['accuracy']} "
            f"health_mae={report['health_score']['metrics']['mae']} "
            f"rul_mae={report['rul_hours']['metrics']['mae']}h",
            flush=True,
        )

    metrics_path = artifacts_dir / "metrics.json"
    metrics_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved model bundles and metrics to {artifacts_dir}")
    return summary


if __name__ == "__main__":
    train_all()
