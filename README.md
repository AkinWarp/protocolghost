# ProtocolGhost

![ProtocolGhost interface preview](docs/preview.png)

**ProtocolGhost** is a niche classroom lab assistant for electronics, Arduino, Raspberry Pi, and IoT experiments. It turns a written protocol into a live checklist, validates measurements with physical units, checks simple electrical relationships, inspects sensor CSV files, and exports a traceable lab record.

The application is deliberately not a general chatbot. Its job is to answer one narrow question:

> Did the student follow the procedure, and is the collected data internally believable?

## Included in this MVP

- Clean responsive HTML/CSS/JavaScript dashboard
- FastAPI backend with automatic API documentation
- PDF, TXT, Markdown, and CSV protocol input
- Optional Groq-powered JSON extraction
- Deterministic protocol parser when no API key is available
- Unit conversion and validation with Pint
- Ohm's law consistency check for voltage, current, and resistance
- User-defined expected minimum and maximum values
- Sensor-log analysis with pandas
- Missing-value, potential-outlier, frozen-channel, and timing checks
- Lightweight canvas chart with no frontend framework or CDN dependency
- Markdown lab-record generation
- Demo protocol and deliberately imperfect sensor log
- Core unit tests and Dockerfile

## Project layout

```text
protocolghost/
├── main.py
├── requirements.txt
├── Dockerfile
├── .env.example
├── services/
│   ├── protocol_parser.py
│   ├── measurements.py
│   ├── csv_analyzer.py
│   └── reporting.py
├── static/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── samples/
│   ├── sample_protocol.txt
│   └── sample_sensor_log.csv
├── tests/
│   └── test_core.py
└── training/
    ├── schema.json
    ├── example_training.jsonl
    └── validate_dataset.py
```

## Run locally

Python 3.10 or newer is recommended.

```bash
cd protocolghost
python -m venv .venv
```

Activate the environment:

```bash
# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Install and launch:

```bash
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload
```

Open `http://127.0.0.1:8000`.

The application runs without Groq. In that mode, protocol extraction uses local rules, while all measurement and CSV checks remain available.

## Enable Groq extraction

Create a Groq API key and put it only in the server-side `.env` file:

```env
GROQ_API_KEY=your_key_here
GROQ_MODEL=openai/gpt-oss-20b
```

Restart Uvicorn. The browser never receives the API key.

The model name is configurable because hosted-model availability can change. Check the Groq models page before deployment.

## Run with Docker

```bash
docker build -t protocolghost .
docker run --rm -p 8000:8000 --env-file .env protocolghost
```

## Run tests

```bash
pytest -q
```

## API endpoints

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/health` | Service and AI configuration status |
| `GET` | `/api/config` | Public non-secret runtime configuration |
| `POST` | `/api/protocol/parse` | Extract a structured checklist from text or a document |
| `POST` | `/api/measurements/check` | Validate readings, units, ranges, and Ohm's law |
| `POST` | `/api/logs/analyze` | Analyze a delimited sensor log |
| `POST` | `/api/report` | Generate a Markdown experiment record |
| `GET` | `/docs` | Interactive FastAPI/OpenAPI documentation |

## Example measurement request

```json
{
  "measurements": [
    {"name": "Voltage", "value": 5, "unit": "V"},
    {"name": "Current", "value": 250, "unit": "mA"},
    {"name": "Resistance", "value": 20, "unit": "ohm"}
  ]
}
```

## Design decisions

### The LLM extracts; Python verifies

The LLM is used for tasks that require language understanding, such as identifying procedure steps, objectives, warnings, and required outputs. Deterministic Python code performs calculations, unit conversion, range checks, and CSV statistics. This reduces the chance that a fluent model response is mistaken for a validated calculation.

### Graceful fallback

A school demo should not fail simply because an API key is absent or an external service is unavailable. The local parser extracts numbered steps and command-style instructions. The UI reports which extraction engine was used.

### Traceability over hidden automation

The interface keeps the original extracted instructions visible. It does not silently “fix” a reading or delete an outlier. The report preserves warnings and incomplete steps for review.

## Important limitations

- This is an educational MVP, not a certified safety system.
- Broad plausibility ranges are intentionally conservative and are not sensor-specific specifications.
- IQR outlier detection identifies unusual values; it does not prove that a value is wrong.
- PDF extraction works best on text-based PDFs. Scanned documents would need an OCR layer.
- The in-browser checklist is not stored in a database, so refreshing the page resets the session.
- Production deployment should add authentication, persistent experiment records, malware scanning, rate limits, audit logging, and per-course rule configuration.

## Strong next upgrades

1. Add SQLite or PostgreSQL experiment sessions.
2. Let instructors define allowed sensors, ranges, equations, and critical steps.
3. Add serial-port ingestion through a small local agent instead of manual CSV upload.
4. Store each action as an append-only event for stronger traceability.
5. Add protocol-version comparison so changed instructions are detected.
6. Add a retrieval layer for equipment manuals, while citing the exact page used.
7. Evaluate extraction against instructor-labeled protocols before attempting fine-tuning.

See `HELPFUL_RESOURCES.md` and `TRAINING_ROADMAP.md` for references and a path toward a specialized model.
