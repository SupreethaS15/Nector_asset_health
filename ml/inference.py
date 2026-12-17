"""Validation, imputation, ML inference, and SHAP/baseline explanations."""

from __future__ import annotations

import os

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "4")

from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import shap

from ml.config import (
    ARTIFACTS_DIR,
    SENSOR_BOUNDS,
    SENSOR_COLUMNS,
    SENSOR_LABELS,
    score_to_health_band,
)


@lru_cache(maxsize=8)
def load_bundle(asset_type: str, artifacts_dir: str = str(ARTIFACTS_DIR)) -> dict[str, Any]:
    path = Path(artifacts_dir) / f"{asset_type}_bundle.joblib"
    if not path.exists():
        raise FileNotFoundError(
            f"Model bundle not found for '{asset_type}' at {path}. Run `python -m ml.train` first."
        )
    return joblib.load(path)


@lru_cache(maxsize=8)
def _load_shap_explainer(asset_type: str, artifacts_dir: str = str(ARTIFACTS_DIR)) -> shap.TreeExplainer | None:
    bundle = load_bundle(asset_type, artifacts_dir)
    health_pipe = bundle["health_model"]
    estimator = health_pipe.named_steps["model"]
    try:
        return shap.TreeExplainer(estimator)
    except Exception:
        return None


def validate_and_clean_reading(
    asset_type: str,
    raw_metrics: dict[str, Any],
    recent_history: list[dict[str, Any]] | None = None,
    artifacts_dir: str = str(ARTIFACTS_DIR),
) -> tuple[dict[str, float] | None, str, list[str]]:
    """Validate sensor values and handle missing / invalid / new-asset cold-start cases.

    Returns:
        (cleaned_metrics_or_None, data_issue, notes)
        - data_issue == "invalid": physically impossible reading detected (quarantined, not scored)
        - data_issue == "missing": one or more sensors missing, imputed from asset history or healthy median
        - data_issue == "none": all sensors present and within physical bounds
    """
    if asset_type not in SENSOR_COLUMNS:
        raise ValueError(f"Unsupported asset_type '{asset_type}' for ML scoring.")

    features = SENSOR_COLUMNS[asset_type]
    bounds = SENSOR_BOUNDS[asset_type]
    bundle = load_bundle(asset_type, artifacts_dir)
    baselines = bundle["baselines"]
    history = recent_history or []

    invalid_notes: list[str] = []
    missing_cols: list[str] = []
    cleaned: dict[str, float] = {}

    for col in features:
        val = raw_metrics.get(col)
        if val is None or (isinstance(val, float) and np.isnan(val)):
            missing_cols.append(col)
            continue

        try:
            fval = float(val)
        except (TypeError, ValueError):
            invalid_notes.append(f"{col}='{val}' is not numeric")
            continue

        if not np.isfinite(fval):
            invalid_notes.append(f"{col} is non-finite")
            continue

        lo, hi = bounds[col]
        if fval < lo or fval > hi:
            invalid_notes.append(f"{col}={fval:.3f} outside valid physical bounds [{lo}, {hi}]")
            continue

        cleaned[col] = fval

    if invalid_notes:
        return None, "invalid", invalid_notes

    notes: list[str] = []
    if missing_cols:
        for col in missing_cols:
            # Prefer recent valid readings from this asset; fall back to healthy baseline median (cold start)
            hist_vals = [
                float(r[col])
                for r in history
                if r.get(col) is not None and np.isfinite(float(r[col]))
            ]
            if hist_vals:
                imputed = float(np.median(hist_vals))
                source = "asset recent median"
            else:
                imputed = float(baselines[col]["median"])
                source = "asset-type healthy baseline (cold start)"
            cleaned[col] = round(imputed, 4)
            notes.append(f"Imputed missing '{col}'={cleaned[col]} from {source}")
        return cleaned, "missing", notes

    return cleaned, "none", notes


def score_reading(
    asset_type: str,
    cleaned_metrics: dict[str, float],
    artifacts_dir: str = str(ARTIFACTS_DIR),
    compute_shap: bool = True,
) -> dict[str, Any]:
    """Run health score, failure probability, fault diagnosis, RUL, and explanation."""
    bundle = load_bundle(asset_type, artifacts_dir)
    features = bundle["features"]
    baselines = bundle["baselines"]

    row_df = pd.DataFrame([[cleaned_metrics[c] for c in features]], columns=features)

    health_score = float(np.clip(bundle["health_model"].predict(row_df)[0], 0.0, 100.0))
    rul_hours = int(round(float(np.clip(bundle["rul_model"].predict(row_df)[0], 0.0, 500.0))))
    failure_prob = float(np.clip(bundle["failure_model"].predict_proba(row_df)[0, 1], 0.0, 1.0))

    fault_probs = bundle["fault_model"].predict_proba(row_df)[0]
    fault_classes = bundle["fault_classes"]
    top_idx = int(np.argmax(fault_probs))
    predicted_fault = str(fault_classes[top_idx])
    fault_confidence = float(fault_probs[top_idx])

    explanation = _explain_prediction(
        asset_type=asset_type,
        features=features,
        cleaned_metrics=cleaned_metrics,
        baselines=baselines,
        row_df=row_df,
        bundle=bundle,
        artifacts_dir=artifacts_dir,
        compute_shap=compute_shap,
    )

    return {
        "health_score": round(health_score, 2),
        "health_band": score_to_health_band(health_score),
        "failure_probability": round(failure_prob, 4),
        "rul_hours": rul_hours,
        "predicted_fault": predicted_fault,
        "fault_confidence": round(fault_confidence, 4),
        "explanation": explanation,
    }


def _explain_prediction(
    asset_type: str,
    features: list[str],
    cleaned_metrics: dict[str, float],
    baselines: dict[str, dict[str, float]],
    row_df: pd.DataFrame,
    bundle: dict[str, Any],
    artifacts_dir: str,
    compute_shap: bool = True,
) -> list[dict[str, Any]]:
    """Return top 3 sensor drivers pushing health score down (SHAP + baseline z-score)."""
    shap_impacts: np.ndarray | None = None
    explainer = _load_shap_explainer(asset_type, artifacts_dir) if compute_shap else None
    if explainer is not None:
        try:
            imputed = bundle["health_model"].named_steps["imputer"].transform(row_df)
            vals = explainer.shap_values(imputed)
            if isinstance(vals, list):
                vals = vals[0]
            shap_impacts = np.asarray(vals).reshape(-1)
        except Exception:
            shap_impacts = None

    drivers: list[dict[str, Any]] = []
    for i, col in enumerate(features):
        val = cleaned_metrics[col]
        base = baselines[col]
        z = (val - base["mean"]) / max(base["std"], 1e-6)
        shap_val = float(shap_impacts[i]) if shap_impacts is not None else -abs(z)

        # Negative SHAP pushes predicted health_score downward; combine with |z| magnitude
        downward_score = max(0.0, -shap_val) * 2.0 + abs(z) * 0.5
        direction = "above" if val >= base["mean"] else "below"
        drivers.append({
            "sensor": col,
            "label": SENSOR_LABELS.get(col, col),
            "value": round(val, 3),
            "baseline_mean": round(base["mean"], 3),
            "z_score": round(z, 2),
            "shap_impact": round(shap_val, 3),
            "direction": direction,
            "summary": f"{SENSOR_LABELS.get(col, col)} is {abs(z):.1f}σ {direction} healthy baseline ({val:.2f} vs {base['mean']:.2f})",
            "_rank": downward_score,
        })

    drivers.sort(key=lambda d: d["_rank"], reverse=True)
    top = drivers[:3]
    for item in top:
        item.pop("_rank", None)
    return top
