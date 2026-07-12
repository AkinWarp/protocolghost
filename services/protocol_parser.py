from __future__ import annotations

import json
import os
import re
import uuid
from typing import Any

import pymupdf

try:
    from groq import Groq
except ImportError:  # The app still works in deterministic mode.
    Groq = None  # type: ignore[assignment]

MAX_PROTOCOL_CHARS = 40_000
MAX_PDF_PAGES = 50

CRITICAL_WORDS = {
    "calibrate",
    "calibration",
    "disconnect",
    "power off",
    "do not",
    "warning",
    "caution",
    "wait",
    "stabilize",
    "record",
    "measure",
    "verify",
}


def extract_document_text(content: bytes, filename: str) -> str:
    """Extract text from a supported uploaded protocol document."""
    lower_name = filename.lower()
    if lower_name.endswith(".pdf"):
        try:
            document = pymupdf.open(stream=content, filetype="pdf")
        except Exception as exc:  # pragma: no cover - library-specific failures
            raise ValueError("The PDF could not be opened.") from exc

        if document.page_count > MAX_PDF_PAGES:
            document.close()
            raise ValueError(f"PDFs are limited to {MAX_PDF_PAGES} pages in this MVP.")

        pages: list[str] = []
        try:
            for page in document:
                pages.append(page.get_text("text", sort=True))
        finally:
            document.close()
        text = "\n\n".join(pages)
    elif lower_name.endswith((".txt", ".md", ".csv")):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
    else:
        raise ValueError("Use a PDF, TXT, MD, or CSV file for the protocol.")

    text = _clean_text(text)
    if not text:
        raise ValueError("No readable text was found in the uploaded document.")
    return text[:MAX_PROTOCOL_CHARS]


def parse_protocol_text(text: str, source_name: str, use_ai: bool = True) -> dict[str, Any]:
    """Parse protocol text with Groq when configured, otherwise use local rules."""
    cleaned = _clean_text(text)[:MAX_PROTOCOL_CHARS]
    if not cleaned:
        raise ValueError("Enter or upload a protocol before parsing.")

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if use_ai and api_key and Groq is not None:
        try:
            result = _parse_with_groq(cleaned, source_name, api_key)
            result["engine"] = "groq"
            return result
        except Exception as exc:
            fallback = _parse_heuristically(cleaned, source_name)
            fallback["engine"] = "heuristic-fallback"
            fallback["engine_note"] = (
                "Groq extraction was unavailable, so ProtocolGhost used its local parser. "
                f"Reason: {_safe_error(exc)}"
            )
            return fallback

    result = _parse_heuristically(cleaned, source_name)
    result["engine"] = "heuristic"
    if use_ai and not api_key:
        result["engine_note"] = "Add GROQ_API_KEY on the server to enable LLM extraction."
    return result


def _parse_with_groq(text: str, source_name: str, api_key: str) -> dict[str, Any]:
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    client = Groq(api_key=api_key)
    schema_description = """
Return one JSON object with exactly this shape:
{
  "title": "short experiment title",
  "objective": "one-sentence objective",
  "steps": [
    {
      "title": "short action label",
      "instruction": "complete instruction",
      "critical": true,
      "expected_inputs": ["measurement or confirmation expected at this step"]
    }
  ],
  "warnings": ["safety, calibration, timing, or data-quality warning"],
  "expected_outputs": ["required graph, table, calculation, or report item"]
}
Rules:
- Keep the original order.
- Produce 3 to 30 steps.
- Do not invent equipment, values, hazards, or requirements absent from the source.
- Mark a step critical only when skipping or changing it could affect safety or data validity.
- Use empty arrays when the source does not specify an item.
- Respond with JSON only.
""".strip()

    completion = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": (
                    "You convert school electronics and IoT laboratory procedures into "
                    "faithful, structured checklists. Never add unsupported scientific claims.\n\n"
                    + schema_description
                ),
            },
            {
                "role": "user",
                "content": f"Source file: {source_name}\n\nPROTOCOL:\n{text}",
            },
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
        max_completion_tokens=3_000,
    )

    raw = completion.choices[0].message.content or "{}"
    payload = json.loads(raw)
    return _sanitize_protocol(payload, source_name)


def _parse_heuristically(text: str, source_name: str) -> dict[str, Any]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = _guess_title(lines, source_name)
    objective = _guess_objective(lines)
    warnings = _find_warnings(lines)
    expected_outputs = _find_expected_outputs(lines)

    step_starts = re.compile(
        r"^(?:step\s*)?(?:\d{1,2}|[ivxlcdm]{1,5})\s*[.):-]\s*(.+)$",
        re.IGNORECASE,
    )
    bullet_starts = re.compile(r"^[\-•*]\s+(.+)$")

    chunks: list[str] = []
    current = ""
    for line in lines:
        numbered = step_starts.match(line)
        bullet = bullet_starts.match(line)
        if numbered or bullet:
            if current:
                chunks.append(current.strip())
            current = (numbered or bullet).group(1).strip()  # type: ignore[union-attr]
        elif current and len(current) < 500:
            current = f"{current} {line}"
    if current:
        chunks.append(current.strip())

    # Some worksheets use one instruction per plain line without numbering.
    if len(chunks) < 3:
        command_words = re.compile(
            r"^(connect|disconnect|open|close|place|set|select|measure|record|wait|"
            r"calculate|plot|upload|run|verify|check|turn|insert|remove|repeat|observe|"
            r"calibrate|configure|write|save)\b",
            re.IGNORECASE,
        )
        chunks = [line for line in lines if command_words.match(line)]

    # Last-resort sentence segmentation keeps the demo useful for prose protocols.
    if len(chunks) < 3:
        sentences = re.split(r"(?<=[.!?])\s+", text)
        chunks = [sentence.strip() for sentence in sentences if 15 <= len(sentence.strip()) <= 500]

    deduped: list[str] = []
    seen: set[str] = set()
    for chunk in chunks:
        normalized = re.sub(r"\W+", " ", chunk.lower()).strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            deduped.append(chunk)

    steps = [_step_from_text(chunk, index + 1) for index, chunk in enumerate(deduped[:30])]
    if not steps:
        steps = [
            {
                "id": "step-1",
                "title": "Review the protocol",
                "instruction": text[:700],
                "critical": True,
                "expected_inputs": ["Confirm the procedure has been reviewed"],
            }
        ]

    return {
        "id": str(uuid.uuid4()),
        "source_name": source_name,
        "title": title,
        "objective": objective,
        "steps": steps,
        "warnings": warnings,
        "expected_outputs": expected_outputs,
        "raw_character_count": len(text),
    }


def _sanitize_protocol(payload: dict[str, Any], source_name: str) -> dict[str, Any]:
    raw_steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
    steps: list[dict[str, Any]] = []
    for index, raw_step in enumerate(raw_steps[:30], start=1):
        if not isinstance(raw_step, dict):
            continue
        instruction = str(raw_step.get("instruction", "")).strip()
        title = str(raw_step.get("title", "")).strip() or _short_title(instruction, index)
        if not instruction:
            instruction = title
        expected = raw_step.get("expected_inputs", [])
        if not isinstance(expected, list):
            expected = []
        steps.append(
            {
                "id": f"step-{index}",
                "title": title[:100],
                "instruction": instruction[:1_200],
                "critical": bool(raw_step.get("critical", False)),
                "expected_inputs": [str(item)[:200] for item in expected[:6]],
            }
        )

    if not steps:
        raise ValueError("The LLM response did not contain usable steps.")

    warnings = payload.get("warnings", [])
    outputs = payload.get("expected_outputs", [])
    return {
        "id": str(uuid.uuid4()),
        "source_name": source_name,
        "title": str(payload.get("title", "Untitled experiment"))[:140],
        "objective": str(payload.get("objective", "Follow the extracted procedure accurately."))[:500],
        "steps": steps,
        "warnings": [str(item)[:300] for item in warnings[:12]] if isinstance(warnings, list) else [],
        "expected_outputs": [str(item)[:300] for item in outputs[:12]] if isinstance(outputs, list) else [],
    }


def _step_from_text(text: str, index: int) -> dict[str, Any]:
    lowered = text.lower()
    expected_inputs: list[str] = []
    if any(word in lowered for word in ("record", "measure", "reading", "value")):
        expected_inputs.append("Record the requested measurement")
    if any(word in lowered for word in ("wait", "stabilize", "seconds", "minutes")):
        expected_inputs.append("Confirm the required timing was followed")
    if "calibrat" in lowered:
        expected_inputs.append("Record calibration completion or reference value")

    return {
        "id": f"step-{index}",
        "title": _short_title(text, index),
        "instruction": text[:1_200],
        "critical": any(word in lowered for word in CRITICAL_WORDS),
        "expected_inputs": expected_inputs,
    }


def _short_title(text: str, index: int) -> str:
    clean = re.sub(r"\s+", " ", text).strip(" .:-")
    words = clean.split()
    if not words:
        return f"Step {index}"
    title = " ".join(words[:9])
    return title if len(words) <= 9 else f"{title}…"


def _guess_title(lines: list[str], source_name: str) -> str:
    for line in lines[:12]:
        if 4 <= len(line) <= 120 and not re.match(r"^(name|date|student|course)\s*:", line, re.I):
            if not re.match(r"^(step\s*)?\d+[.):-]", line, re.I):
                return line.strip("# ")
    return os.path.splitext(source_name)[0].replace("_", " ").title() or "Untitled experiment"


def _guess_objective(lines: list[str]) -> str:
    for index, line in enumerate(lines):
        match = re.match(r"^(objective|aim|purpose)\s*[:.-]?\s*(.*)$", line, re.I)
        if match:
            value = match.group(2).strip()
            if value:
                return value[:500]
            if index + 1 < len(lines):
                return lines[index + 1][:500]
    return "Follow the procedure while preserving measurement quality and traceability."


def _find_warnings(lines: list[str]) -> list[str]:
    warnings: list[str] = []
    for line in lines:
        lowered = line.lower()
        if any(token in lowered for token in ("warning", "caution", "do not", "danger", "safety")):
            warnings.append(line[:300])
    return warnings[:12]


def _find_expected_outputs(lines: list[str]) -> list[str]:
    outputs: list[str] = []
    for line in lines:
        lowered = line.lower()
        if any(token in lowered for token in ("submit", "graph", "plot", "table", "report", "calculate")):
            outputs.append(line[:300])
    return outputs[:12]


def _clean_text(text: str) -> str:
    text = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _safe_error(exc: Exception) -> str:
    message = re.sub(r"\s+", " ", str(exc)).strip()
    return (message[:180] or exc.__class__.__name__).replace(os.getenv("GROQ_API_KEY", ""), "***")
