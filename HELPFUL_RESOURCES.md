# Helpful resources for ProtocolGhost

These references are useful for extending the project. Review each source's license and terms before using its content in a training dataset.

## Core implementation

- **Groq text generation and Python SDK**  
  https://console.groq.com/docs/text-chat  
  Use this for server-side chat-completion calls and current parameter examples.

- **Groq supported models**  
  https://console.groq.com/docs/models  
  Check this before deployment rather than permanently assuming a model ID remains available.

- **Groq structured outputs**  
  https://console.groq.com/docs/structured-outputs  
  JSON Object Mode guarantees valid JSON syntax but not full schema compliance. Validate and sanitize every response in Python, as this project does.

- **FastAPI file uploads**  
  https://fastapi.tiangolo.com/tutorial/request-files/  
  Covers `UploadFile`, multipart form data, and the `python-multipart` dependency.

- **FastAPI static files**  
  https://fastapi.tiangolo.com/tutorial/static-files/  
  Useful for serving the vanilla HTML, CSS, and JavaScript frontend from the same application.

- **PyMuPDF text extraction**  
  https://pymupdf.readthedocs.io/en/latest/recipes-text.html  
  The `sort=True` option can improve approximate reading order for many text PDFs.

- **Pint units library**  
  https://pint.readthedocs.io/  
  Use it for unit parsing, dimensional compatibility, conversions, and quantity arithmetic.

- **pandas CSV parser**  
  https://pandas.pydata.org/pandas-docs/stable/reference/api/pandas.read_csv.html  
  Useful when adding explicit delimiter, date, chunking, or data-type controls.

- **Pydantic models**  
  https://docs.pydantic.dev/latest/concepts/models/  
  Use stricter models and validators as the API schema grows.

## Scientific and educational references

- **NIST SI Units**  
  https://www.nist.gov/pml/owm/metric-si/si-units  
  Authoritative reference for SI base and derived units.

- **NIST Guide for the Use of SI**  
  https://www.nist.gov/pml/special-publication-811  
  Useful when defining canonical display units, symbols, prefixes, and reporting rules.

- **Arduino built-in examples**  
  https://docs.arduino.cc/built-in-examples/  
  Good inspiration for supported experiment types, serial logging patterns, and common classroom procedures.

- **Arduino Serial reference**  
  https://docs.arduino.cc/language-reference/en/functions/communication/serial/  
  Useful for a later live serial-monitor agent.

- **OpenStax High School Physics Lab Manual**  
  https://assets.openstax.org/oscms-prodcms/media/documents/STUDENT_HS_Physics_Lab_Manual_Full.pdf  
  A useful source for understanding how real student lab protocols, measurement tables, and analysis prompts are written. Confirm the current content license and attribution requirements before dataset use.

- **OpenStax physical quantities and units**  
  https://openstax.org/books/physics/pages/1-3-the-language-of-physics-physical-quantities-and-units  
  Useful for student-facing explanations of units, significant figures, and graphs.

- **UCI sensor-data datasets**  
  https://archive.ics.uci.edu/datasets?Keywords=sensor+data  
  Useful for testing time-series ingestion and anomaly-detection code. Dataset licenses and suitability vary by entry.

## Data to collect yourself

The highest-value dataset will probably be local, permissioned course material rather than a generic internet corpus:

1. Instructor-approved laboratory sheets.
2. Equipment manuals actually used in the course.
3. De-identified serial logs from successful and failed runs.
4. Instructor annotations identifying critical steps and likely student mistakes.
5. Unit-error examples such as mA versus A or kΩ versus Ω.
6. “Protocol drift” examples: skipped calibration, shortened stabilization time, changed sample interval, and missing reference measurements.
7. Required-report outputs and grading-rubric items.

Never include student names, IDs, private feedback, grades, credentials, or restricted course content without permission.
