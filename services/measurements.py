from __future__ import annotations

import math
import re
from typing import Any

from pint import UnitRegistry

ureg = UnitRegistry(autoconvert_offset_to_baseunit=True)

UNIT_ALIASES = {
    "": "dimensionless",
    "%": "percent",
    "percent": "percent",
    "rh": "percent",
    "c": "degC",
    "°c": "degC",
    "celsius": "degC",
    "f": "degF",
    "°f": "degF",
    "kelvin": "kelvin",
    "v": "volt",
    "mv": "millivolt",
    "a": "ampere",
    "ma": "milliampere",
    "ua": "microampere",
    "µa": "microampere",
    "ohm": "ohm",
    "ohms": "ohm",
    "ω": "ohm",
    "kohm": "kiloohm",
    "kω": "kiloohm",
    "mohm": "megaohm",
    "hz": "hertz",
    "khz": "kilohertz",
    "s": "second",
    "sec": "second",
    "ms": "millisecond",
    "min": "minute",
    "pa": "pascal",
    "kpa": "kilopascal",
}

CATEGORY_RULES: list[tuple[re.Pattern[str], str, str, float | None, float | None]] = [
    (re.compile(r"temp", re.I), "temperature", "degC", -80.0, 200.0),
    (re.compile(r"humid|\brh\b", re.I), "humidity", "percent", 0.0, 100.0),
    (re.compile(r"soil.*moist|moisture", re.I), "moisture", "percent", 0.0, 100.0),
    (re.compile(r"voltage|\bvolt|\bv\b", re.I), "voltage", "volt", -1_000.0, 1_000.0),
    (re.compile(r"current|amp|\bi\b", re.I), "current", "ampere", -100.0, 100.0),
    (re.compile(r"resistance|resistor|\bohm|\br\b", re.I), "resistance", "ohm", 0.0, None),
    (re.compile(r"frequency|\bhz\b", re.I), "frequency", "hertz", 0.0, None),
    (re.compile(r"duration|elapsed|time", re.I), "time", "second", 0.0, None),
    (re.compile(r"pressure", re.I), "pressure", "pascal", 0.0, None),
]


def check_measurements(measurements: list[dict[str, Any]]) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    normalized: list[dict[str, Any]] = []
    typed_values: dict[str, Any] = {}

    if not measurements:
        return {
            "status": "blocked",
            "score": 0,
            "summary": "No measurements were provided.",
            "issues": [
                {
                    "severity": "error",
                    "title": "Nothing to check",
                    "detail": "Add at least one measurement with a value and unit.",
                    "recommendation": "Enter a reading from the current protocol step.",
                }
            ],
            "normalized": [],
        }

    for index, item in enumerate(measurements, start=1):
        name = str(item.get("name", "")).strip() or f"Measurement {index}"
        unit = str(item.get("unit", "")).strip()
        value = item.get("value")

        try:
            numeric_value = float(value)
            if not math.isfinite(numeric_value):
                raise ValueError
        except (TypeError, ValueError):
            issues.append(
                _issue(
                    "error",
                    f"Invalid value for {name}",
                    "The reading is not a finite number.",
                    "Re-enter the value exactly as shown by the instrument.",
                )
            )
            continue

        category, canonical_unit, lower, upper = _classify(name)
        try:
            quantity = numeric_value * ureg(_normalize_unit(unit))
            canonical = quantity.to(canonical_unit) if category else quantity
        except Exception:
            issues.append(
                _issue(
                    "error",
                    f"Unknown or incompatible unit for {name}",
                    f"ProtocolGhost could not interpret '{unit or '(blank)'}' for this reading.",
                    f"Use a standard unit such as {_unit_examples(category)}.",
                )
            )
            continue

        canonical_value = float(canonical.magnitude)
        normalized_item = {
            "name": name,
            "category": category or "unclassified",
            "original": f"{numeric_value:g} {unit}".strip(),
            "value": canonical_value,
            "unit": f"{canonical.units:~P}",
        }
        normalized.append(normalized_item)

        if category:
            typed_values[category] = canonical
            if lower is not None and canonical_value < lower:
                issues.append(
                    _issue(
                        "warning",
                        f"Unusual {category} value",
                        f"{name} is below the broad plausibility range used by this electronics/IoT MVP.",
                        "Verify the unit, sensor range, wiring, and calibration before continuing.",
                    )
                )
            if upper is not None and canonical_value > upper:
                issues.append(
                    _issue(
                        "warning",
                        f"Unusual {category} value",
                        f"{name} is above the broad plausibility range used by this electronics/IoT MVP.",
                        "Verify the unit, sensor range, wiring, and calibration before continuing.",
                    )
                )

        expected_min = item.get("expected_min")
        expected_max = item.get("expected_max")
        if expected_min not in (None, ""):
            try:
                minimum = float(expected_min)
                if numeric_value < minimum:
                    issues.append(
                        _issue(
                            "error",
                            f"{name} is below the expected range",
                            f"Recorded {numeric_value:g} {unit}; expected at least {minimum:g} {unit}.",
                            "Pause and verify setup, unit, and measurement conditions.",
                        )
                    )
            except (TypeError, ValueError):
                issues.append(
                    _issue("warning", f"Invalid minimum for {name}", "The expected minimum is not numeric.", "Correct or remove the minimum.")
                )
        if expected_max not in (None, ""):
            try:
                maximum = float(expected_max)
                if numeric_value > maximum:
                    issues.append(
                        _issue(
                            "error",
                            f"{name} is above the expected range",
                            f"Recorded {numeric_value:g} {unit}; expected at most {maximum:g} {unit}.",
                            "Pause and verify setup, unit, and measurement conditions.",
                        )
                    )
            except (TypeError, ValueError):
                issues.append(
                    _issue("warning", f"Invalid maximum for {name}", "The expected maximum is not numeric.", "Correct or remove the maximum.")
                )

    _check_ohms_law(typed_values, issues)

    errors = sum(issue["severity"] == "error" for issue in issues)
    warnings = sum(issue["severity"] == "warning" for issue in issues)
    score = max(0, 100 - errors * 25 - warnings * 10)
    status = "blocked" if errors else "review" if warnings else "clear"
    summary = {
        "clear": "The submitted readings passed the configured checks.",
        "review": "The readings contain warnings that should be reviewed before continuing.",
        "blocked": "One or more readings need correction or confirmation.",
    }[status]

    if not issues and normalized:
        issues.append(
            _issue(
                "info",
                "No immediate inconsistency found",
                "Units parsed correctly and the configured deterministic checks passed.",
                "Continue following the protocol; this result does not replace instrument or instructor guidance.",
            )
        )

    return {
        "status": status,
        "score": score,
        "summary": summary,
        "issues": issues,
        "normalized": normalized,
    }


def _check_ohms_law(typed_values: dict[str, Any], issues: list[dict[str, str]]) -> None:
    if not {"voltage", "current", "resistance"}.issubset(typed_values):
        return

    voltage = typed_values["voltage"].to("volt").magnitude
    current = typed_values["current"].to("ampere").magnitude
    resistance = typed_values["resistance"].to("ohm").magnitude
    predicted_voltage = current * resistance
    scale = max(abs(voltage), abs(predicted_voltage), 1e-9)
    relative_error = abs(voltage - predicted_voltage) / scale

    if relative_error > 0.20:
        issues.append(
            _issue(
                "error",
                "Ohm's law mismatch",
                f"V = I × R predicts {predicted_voltage:.4g} V, but the entered voltage is {voltage:.4g} V ({relative_error:.0%} difference).",
                "Check whether current was entered in A versus mA, confirm resistor value, and repeat the measurement.",
            )
        )
    elif relative_error > 0.10:
        issues.append(
            _issue(
                "warning",
                "Electrical readings are only loosely consistent",
                f"V = I × R predicts {predicted_voltage:.4g} V, a {relative_error:.0%} difference from the entered voltage.",
                "Review component tolerance, meter precision, wiring resistance, and units.",
            )
        )
    else:
        issues.append(
            _issue(
                "info",
                "Ohm's law cross-check passed",
                f"The three readings agree within {relative_error:.1%} using V = I × R.",
                "Keep the original readings and instrument ranges in the lab record.",
            )
        )


def _classify(name: str) -> tuple[str | None, str, float | None, float | None]:
    for pattern, category, unit, lower, upper in CATEGORY_RULES:
        if pattern.search(name):
            return category, unit, lower, upper
    return None, "dimensionless", None, None


def _normalize_unit(unit: str) -> str:
    compact = unit.strip().lower().replace(" ", "")
    return UNIT_ALIASES.get(compact, unit.strip() or "dimensionless")


def _unit_examples(category: str | None) -> str:
    examples = {
        "temperature": "degC or K",
        "humidity": "%",
        "moisture": "%",
        "voltage": "V or mV",
        "current": "A or mA",
        "resistance": "ohm or kohm",
        "frequency": "Hz or kHz",
        "time": "s or ms",
        "pressure": "Pa or kPa",
    }
    return examples.get(category, "a Pint-compatible unit")


def _issue(severity: str, title: str, detail: str, recommendation: str) -> dict[str, str]:
    return {
        "severity": severity,
        "title": title,
        "detail": detail,
        "recommendation": recommendation,
    }
