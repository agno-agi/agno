# Docling tools test log

## 2026-12-24 · Offline checks

The development and demo environments imported all four scripts without credentials or network access. Both used the real Agno toolkit with a simulated Docling converter. Docling, OCR models, live model responses and transcription remain untested. The checks did not read or play media.

### paths.py

**Status:** PASS (offline)

**Description:** Ran the path listing and checked the returned paths.

**Result:** Nine names resolved under the Knowledge samples folder.

### run.py

**Status:** PASS (offline)

**Description:** Verified the parser list, both inline conversions, nine file choices and eight output formats with inert results.

**Result:** The toolkit chose the requested export method and rejected WebVTT for a PDF and an export flag without a file.

### basic_examples.py

**Status:** PASS (offline)

**Description:** Captured the agent prompt before generation.

**Result:** One request referenced the coffee guide. The agent exposed only `convert_to_markdown`.

### ocr_example.py

**Status:** PASS (offline)

**Description:** Checked PDF conversion options and the preview.

**Result:** The converter received full-page OCR with Portuguese and English, table detection and a 120-second timeout. The preview printed the simulated Markdown.
