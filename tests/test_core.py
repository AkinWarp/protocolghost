from services.csv_analyzer import analyze_csv_bytes
from services.measurements import check_measurements
from services.protocol_parser import parse_protocol_text


def test_heuristic_protocol_parser_extracts_ordered_steps() -> None:
    text = """Sensor Lab
Objective: Record stable temperature data.
1. Connect the sensor to pin 2.
2. Wait 30 seconds for stabilization.
3. Record ten temperature readings.
4. Plot temperature versus time.
"""
    result = parse_protocol_text(text, "sensor_lab.txt", use_ai=False)
    assert result["engine"] == "heuristic"
    assert len(result["steps"]) == 4
    assert result["steps"][1]["critical"] is True
    assert "temperature" in result["objective"].lower()


def test_measurement_checker_converts_units_and_checks_ohms_law() -> None:
    result = check_measurements(
        [
            {"name": "Voltage", "value": 5, "unit": "V"},
            {"name": "Current", "value": 250, "unit": "mA"},
            {"name": "Resistance", "value": 20, "unit": "ohm"},
        ]
    )
    assert result["status"] == "clear"
    assert any("Ohm's law" in issue["title"] for issue in result["issues"])
    current = next(item for item in result["normalized"] if item["category"] == "current")
    assert current["value"] == 0.25


def test_measurement_checker_flags_range_error() -> None:
    result = check_measurements(
        [{"name": "Voltage", "value": 8, "unit": "V", "expected_min": 4.5, "expected_max": 5.2}]
    )
    assert result["status"] == "blocked"
    assert any(issue["severity"] == "error" for issue in result["issues"])


def test_csv_analyzer_finds_outlier_and_timing_gap() -> None:
    content = b"timestamp,temperature_C\n2026-01-01T00:00:00,24.0\n2026-01-01T00:00:02,24.1\n2026-01-01T00:00:04,24.0\n2026-01-01T00:00:20,60.0\n2026-01-01T00:00:22,24.1\n"
    result = analyze_csv_bytes(content, "sensor.csv")
    assert result["rows"] == 5
    assert result["potential_outliers"] >= 1
    assert result["timing"] is not None


def test_pdf_text_extraction() -> None:
    import pymupdf
    from services.protocol_parser import extract_document_text

    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Voltage Divider Lab")
    pdf_bytes = document.tobytes()
    document.close()

    text = extract_document_text(pdf_bytes, "lab.pdf")
    assert "Voltage Divider Lab" in text
