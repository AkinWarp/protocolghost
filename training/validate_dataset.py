from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

REQUIRED_OUTPUT_KEYS = {"title", "objective", "steps", "warnings", "expected_outputs"}
REQUIRED_STEP_KEYS = {"title", "instruction", "critical", "expected_inputs"}


def validate_record(record: Any, line_number: int) -> list[str]:
    errors: list[str] = []
    if not isinstance(record, dict):
        return [f"line {line_number}: record must be a JSON object"]

    for key in ("id", "source", "input", "output"):
        if key not in record:
            errors.append(f"line {line_number}: missing '{key}'")

    output = record.get("output")
    if not isinstance(output, dict):
        errors.append(f"line {line_number}: output must be an object")
        return errors

    missing_output = REQUIRED_OUTPUT_KEYS - output.keys()
    if missing_output:
        errors.append(f"line {line_number}: output missing {sorted(missing_output)}")

    steps = output.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append(f"line {line_number}: output.steps must be a non-empty array")
        return errors

    for index, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            errors.append(f"line {line_number}, step {index}: step must be an object")
            continue
        missing_step = REQUIRED_STEP_KEYS - step.keys()
        if missing_step:
            errors.append(f"line {line_number}, step {index}: missing {sorted(missing_step)}")
        if "critical" in step and not isinstance(step["critical"], bool):
            errors.append(f"line {line_number}, step {index}: critical must be boolean")
        if "expected_inputs" in step and not isinstance(step["expected_inputs"], list):
            errors.append(f"line {line_number}, step {index}: expected_inputs must be an array")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ProtocolGhost JSONL training records.")
    parser.add_argument("path", type=Path, help="Path to a JSONL dataset")
    args = parser.parse_args()

    if not args.path.is_file():
        print(f"error: file not found: {args.path}")
        return 2

    errors: list[str] = []
    records = 0
    with args.path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            records += 1
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"line {line_number}: invalid JSON ({exc.msg})")
                continue
            errors.extend(validate_record(record, line_number))

    if errors:
        print("Dataset validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"Validated {records} record(s): no structural errors found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
