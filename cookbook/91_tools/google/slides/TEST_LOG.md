# Test Log

## Slides examples

Ran each command in development and demo with isolated data and network access blocked. Scripted OpenAI responses and synthetic Google SDK results exercised the real Agno code. The development environment used the optional Google packages from demo. All imports were quiet and required no credentials. Checked the default, declined and confirmed cases for each write mode. Only confirmed runs issued simulated write requests. No real authorization, external calls or account changes.

### basic.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/slides/basic.py` with fixtures. Preview a title slide before creating a new Google presentation.

**Result:** Only a confirmed run created a deck. Title and subtitle targeted the returned placeholders.

---

### content_reader.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/slides/content_reader.py` with fixtures. Pair Google Slides metadata with extracted text to make a structured summary.

**Result:** Matched the text to its slide object ID before requesting a structured summary.

---

### media_slides.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/slides/media_slides.py --video-id FakeId12345` with fixtures. Preview a video reference and caption for a new Google presentation.

**Result:** Only a synthetic video ID and caption geometry went into the intercepted slide requests. No media access or playback.

---

### presentation_builder.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/slides/presentation_builder.py` with fixtures. Plan a five-slide review with sample metrics and an editable table.

**Result:** Checked five layouts and the table content against the generated slide ID.

---
