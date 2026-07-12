from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from services.csv_analyzer import analyze_csv_bytes
from services.measurements import check_measurements
from services.protocol_parser import extract_document_text, parse_protocol_text
from services.reporting import build_markdown_report

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
SAMPLES_DIR = BASE_DIR / "samples"
load_dotenv(BASE_DIR / ".env")

MAX_PROTOCOL_UPLOAD = 8 * 1024 * 1024
MAX_CSV_UPLOAD = 8 * 1024 * 1024

app = FastAPI(
    title="ProtocolGhost API",
    version="0.1.0",
    description="A niche lab-procedure and sensor-data guardian for electronics and IoT classes.",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/samples", StaticFiles(directory=SAMPLES_DIR), name="samples")


class MeasurementItem(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    value: float | str
    unit: str = Field(default="", max_length=40)
    expected_min: float | str | None = None
    expected_max: float | str | None = None


class MeasurementRequest(BaseModel):
    measurements: list[MeasurementItem] = Field(default_factory=list, max_length=50)


class ReportRequest(BaseModel):
    experiment_title: str | None = Field(default=None, max_length=160)
    protocol: dict[str, Any] = Field(default_factory=dict)
    steps: list[dict[str, Any]] = Field(default_factory=list)
    measurement_result: dict[str, Any] = Field(default_factory=dict)
    log_analysis: dict[str, Any] = Field(default_factory=dict)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "ProtocolGhost",
        "ai_configured": bool(os.getenv("GROQ_API_KEY", "").strip()),
    }


@app.get("/api/config")
def config() -> dict[str, Any]:
    return {
        "ai_configured": bool(os.getenv("GROQ_API_KEY", "").strip()),
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        "max_protocol_mb": MAX_PROTOCOL_UPLOAD // (1024 * 1024),
        "max_csv_mb": MAX_CSV_UPLOAD // (1024 * 1024),
    }


@app.post("/api/protocol/parse")
async def parse_protocol(
    file: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str | None, Form()] = None,
    use_ai: Annotated[bool, Form()] = True,
) -> dict[str, Any]:
    source_name = "pasted-protocol.txt"
    protocol_text = (text or "").strip()

    if file and file.filename:
        content = await _read_upload(file, MAX_PROTOCOL_UPLOAD)
        source_name = Path(file.filename).name
        try:
            extracted = extract_document_text(content, source_name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        protocol_text = f"{protocol_text}\n\n{extracted}".strip() if protocol_text else extracted

    if not protocol_text:
        raise HTTPException(status_code=400, detail="Upload a protocol or paste its text first.")

    try:
        return parse_protocol_text(protocol_text, source_name=source_name, use_ai=use_ai)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # Keep unexpected provider/parser errors out of the UI.
        raise HTTPException(status_code=500, detail="The protocol could not be parsed.") from exc


@app.post("/api/measurements/check")
def measurements_check(request: MeasurementRequest) -> dict[str, Any]:
    return check_measurements([item.model_dump() for item in request.measurements])


@app.post("/api/logs/analyze")
async def analyze_log(file: Annotated[UploadFile, File()]) -> dict[str, Any]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Choose a CSV file first.")
    if not file.filename.lower().endswith((".csv", ".txt")):
        raise HTTPException(status_code=400, detail="Sensor logs must be CSV or delimited TXT files.")

    content = await _read_upload(file, MAX_CSV_UPLOAD)
    try:
        return analyze_csv_bytes(content, Path(file.filename).name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/report")
def create_report(request: ReportRequest) -> dict[str, str]:
    return {"markdown": build_markdown_report(request.model_dump())}


async def _read_upload(file: UploadFile, limit: int) -> bytes:
    content = await file.read(limit + 1)
    await file.close()
    if len(content) > limit:
        raise HTTPException(status_code=413, detail=f"File is larger than {limit // (1024 * 1024)} MB.")
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    return content
