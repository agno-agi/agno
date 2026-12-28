# Docling checks

## 28 December 2026 · Named lessons

### check_formats.py and six preview examples

**Status:** PASS (offline)

**Description:** Check dependency reporting, preview imports and input paths with a stand-in Docling reader.

**Result:** The examples found the slides, documents, images, audio, markup and PDF. The preview helper rejected empty results. The input example handled a path, string, memory buffer and simulated URL. No OCR or transcription model ran.

## 2026-12-24 · Offline verification

### docling_input_types.py

**Status:** PASS (offline)

**Description:** Ran with a simulated reader, in-memory PDF fixture and network access disabled in both development and demo environments.

**Result:** A path, path string and named buffer reached the reader. Only `--remote` added the recipe URL. Live conversion and the download remain untested.

---

## 2026-12-24 · Offline checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py` from the repository root to check safe imports. Paths below are relative to this folder.

Docling was unavailable in the test environments. These checks used a stand-in reader and checked local paths and script flow. Actual conversion, remote downloads, transcription and model output remain unverified.

### check_formats.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the dependency report.

**Result:** The dependency report handled a sample format list and a simulated ready audio backend.

---

### docling_audio.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The WAV, MP3 and MP4 fixtures resolved and reached the preview function.

---

### docling_documents.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The PPTX, DOCX and DOTX fixtures resolved and reached the preview function.

---

### docling_images.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Both invoice fixtures resolved and reached the preview function.

---

### docling_input_types.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The local path, path string, PDF bytes with a filename and URL reached the reader.

---

### docling_markup.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The XML, LaTeX and HTML fixtures resolved and reached the preview function.

---

### docling_pdf.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Four local export choices and both optional remote inputs reached the reader.

---

### docling_xlsx.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The spreadsheet resolved and the example reached the intercepted agent call with simulated ingestion.

---
