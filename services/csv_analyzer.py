from __future__ import annotations

import io
import math
from typing import Any

import numpy as np
import pandas as pd

MAX_CSV_ROWS = 100_000
MAX_CHART_POINTS = 120


def analyze_csv_bytes(content: bytes, filename: str) -> dict[str, Any]:
    try:
        frame = pd.read_csv(io.BytesIO(content), sep=None, engine="python", nrows=MAX_CSV_ROWS)
    except Exception as exc:
        raise ValueError("The CSV could not be parsed. Check its delimiter and headers.") from exc

    frame = frame.dropna(axis=1, how="all")
    if frame.empty or len(frame.columns) == 0:
        raise ValueError("The CSV does not contain a usable table.")

    frame.columns = [str(column).strip() or f"column_{index + 1}" for index, column in enumerate(frame.columns)]
    anomalies: list[dict[str, Any]] = []
    column_stats: list[dict[str, Any]] = []
    numeric_columns: list[str] = []

    for column in frame.columns:
        series = frame[column]
        numeric = pd.to_numeric(series, errors="coerce")
        usable_ratio = float(numeric.notna().mean())
        if usable_ratio < 0.65:
            continue

        numeric_columns.append(column)
        frame[column] = numeric
        clean = numeric.dropna()
        if clean.empty:
            continue

        q1 = clean.quantile(0.25)
        q3 = clean.quantile(0.75)
        iqr = q3 - q1
        if iqr > 0:
            lower = q1 - 1.5 * iqr
            upper = q3 + 1.5 * iqr
            outlier_mask = (numeric < lower) | (numeric > upper)
        else:
            outlier_mask = pd.Series(False, index=numeric.index)

        outlier_indices = list(numeric.index[outlier_mask])
        missing_count = int(numeric.isna().sum())
        if missing_count:
            anomalies.append(
                {
                    "severity": "warning",
                    "column": column,
                    "row": None,
                    "message": f"{missing_count} missing or non-numeric value(s).",
                }
            )
        for row_index in outlier_indices[:5]:
            anomalies.append(
                {
                    "severity": "warning",
                    "column": column,
                    "row": int(row_index) + 2,
                    "message": f"Potential outlier: {_safe_float(numeric.loc[row_index])}",
                }
            )

        if len(clean) >= 4 and float(clean.std(ddof=0)) == 0.0:
            anomalies.append(
                {
                    "severity": "info",
                    "column": column,
                    "row": None,
                    "message": "The value is constant across all valid rows; verify that the sensor was updating.",
                }
            )

        column_stats.append(
            {
                "name": column,
                "count": int(clean.count()),
                "missing": missing_count,
                "mean": _safe_float(clean.mean()),
                "std": _safe_float(clean.std(ddof=0)),
                "min": _safe_float(clean.min()),
                "max": _safe_float(clean.max()),
                "outliers": int(outlier_mask.sum()),
            }
        )

    timing = _analyze_timing(frame, anomalies)
    chart = _build_chart(frame, numeric_columns)

    if not numeric_columns:
        anomalies.append(
            {
                "severity": "warning",
                "column": None,
                "row": None,
                "message": "No mostly numeric sensor column was detected.",
            }
        )

    missing_total = int(frame.isna().sum().sum())
    outlier_total = sum(int(item.get("outliers", 0)) for item in column_stats)
    status = "review" if missing_total or outlier_total or not numeric_columns else "clear"

    return {
        "filename": filename,
        "status": status,
        "rows": int(len(frame)),
        "columns": int(len(frame.columns)),
        "column_names": list(frame.columns),
        "numeric_columns": numeric_columns,
        "missing_cells": missing_total,
        "potential_outliers": outlier_total,
        "column_stats": column_stats,
        "timing": timing,
        "anomalies": anomalies[:30],
        "chart": chart,
        "truncated": len(frame) >= MAX_CSV_ROWS,
    }


def _analyze_timing(frame: pd.DataFrame, anomalies: list[dict[str, Any]]) -> dict[str, Any] | None:
    timestamp_column = next(
        (column for column in frame.columns if any(token in column.lower() for token in ("timestamp", "datetime", "date", "time"))),
        None,
    )
    if not timestamp_column:
        return None

    raw = frame[timestamp_column]
    parsed = pd.to_datetime(raw, errors="coerce", utc=True)
    if parsed.notna().mean() < 0.65:
        numeric = pd.to_numeric(raw, errors="coerce")
        if numeric.notna().mean() < 0.65:
            return None
        diffs = numeric.diff().dropna().astype(float)
        unit = "source units"
    else:
        diffs = parsed.diff().dt.total_seconds().dropna()
        unit = "seconds"

    diffs = diffs[np.isfinite(diffs)]
    if diffs.empty:
        return None

    mean_interval = float(diffs.mean())
    median_interval = float(diffs.median())
    std_interval = float(diffs.std(ddof=0))
    variability = std_interval / abs(mean_interval) if mean_interval else math.inf

    if (diffs <= 0).any():
        anomalies.append(
            {
                "severity": "error",
                "column": timestamp_column,
                "row": None,
                "message": "Timestamps are duplicated or move backward.",
            }
        )
    if variability > 0.20:
        anomalies.append(
            {
                "severity": "warning",
                "column": timestamp_column,
                "row": None,
                "message": f"Sampling interval varies by about {variability:.0%} relative to its mean.",
            }
        )

    return {
        "column": timestamp_column,
        "mean_interval": _safe_float(mean_interval),
        "median_interval": _safe_float(median_interval),
        "variability": _safe_float(variability),
        "unit": unit,
    }


def _build_chart(frame: pd.DataFrame, numeric_columns: list[str]) -> dict[str, Any] | None:
    if not numeric_columns:
        return None

    y_column = numeric_columns[0]
    usable = frame[y_column].notna()
    if not usable.any():
        return None

    indices = np.flatnonzero(usable.to_numpy())
    if len(indices) > MAX_CHART_POINTS:
        positions = np.linspace(0, len(indices) - 1, MAX_CHART_POINTS).astype(int)
        indices = indices[positions]

    timestamp_column = next(
        (column for column in frame.columns if any(token in column.lower() for token in ("timestamp", "datetime", "time"))),
        None,
    )
    if timestamp_column:
        x_values = [str(frame.iloc[index][timestamp_column]) for index in indices]
        x_label = timestamp_column
    else:
        x_values = [str(int(index) + 1) for index in indices]
        x_label = "Sample"

    y_values = [_safe_float(frame.iloc[index][y_column]) for index in indices]
    return {
        "x_label": x_label,
        "y_label": y_column,
        "x": x_values,
        "y": y_values,
    }


def _safe_float(value: Any) -> float | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return round(numeric, 6)
