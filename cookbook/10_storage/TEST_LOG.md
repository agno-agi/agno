# Storage checks for `cookbook/10_storage`

## 28 December 2026

### Storage chapter

**Status:** PASS (offline)

**Description:** Import all 66 scripts in isolation and exercise them with temporary data. Run the offline regression tests in `cookbook/scripts/tests/test_storage.py`.

**Result:** All passed. Each example ran at least twice. No paid models, live servers or remote buckets were used in this pass.

See the [quickstart](00_quickstart/TEST_LOG.md), [session](01_sessions/TEST_LOG.md), [media](02_media/TEST_LOG.md) and [database](03_databases/TEST_LOG.md) logs for the individual checks and substitutions.

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. All 57 examples and 19 package initializers passed the import check. Four local workflows and the shared engine example ran directly. The remaining examples used simulated models or services.

Examples 01–04 used SQLite in place of PostgreSQL. Examples 05–11 used real SQLite and Agno media adapters with simulated model replies, HTTP downloads and cloud clients. The local adapter wrote real files. No remote object was created or deleted. Live behavior remains unverified.

### 01_sessions/team_history.py

**Status:** PASS (offline)

**Description:** Run this twice to append a new space fact to the same PostgreSQL team session.

**Result:** The same team session grew from one run to two across two executions.

### 01_sessions/session_summary.py

**Status:** PASS (offline)

**Description:** Read the summary Agno saves after two messages about a travel plan.

**Result:** The saved session contained the simulated summary.

### 01_sessions/chat_history.py

**Status:** PASS (offline)

**Description:** Compare the complete chat history with just the latest exchange.

**Result:** The last run returned two messages from a four-message conversation.

### 01_sessions/summary_limits.py

**Status:** PASS (offline)

**Description:** Compare summary input limits on identical conversations in separate sessions.

**Result:** The last run selected two of four messages. The message limit selected three of four.

### 02_media/local_images.py

**Status:** PASS (offline)

**Description:** Inspect how LocalMediaStorage handles image bytes and optional URLs.

**Result:** Local storage persisted bytes. URL-only input stayed remote unless persistence was enabled. A forced upload failure was reported.

### 02_media/s3_images.py

**Status:** PASS (offline)

**Description:** Inspect how S3MediaStorage handles image bytes and optional URLs.

**Result:** The S3 adapter persisted bytes and distinguished a URL from a downloaded copy.

### 02_media/s3_follow_up.py

**Status:** PASS (offline)

**Description:** Verify the S3 upload before asking about the image in a second turn.

**Result:** The downloaded bytes matched the original before the follow-up turn.

### 02_media/gcs_images.py

**Status:** PASS (offline)

**Description:** Inspect how GCSMediaStorage handles image bytes and optional URLs.

**Result:** The GCS adapter persisted bytes and distinguished a URL from a downloaded copy.

### 02_media/delete_s3_media.py

**Status:** PASS (offline)

**Description:** Compare two session deletions using a new S3 prefix reserved for this run.

**Result:** The object count went from two to two to one. An unrelated object survived. A missing opt-in was rejected.

### 02_media/s3_caption_workflow.py

**Status:** PASS (offline)

**Description:** Inspect the S3 reference for the image in a two-step caption workflow.

**Result:** The two-step workflow saved an image reference.

### 02_media/s3_generate_csv.py

**Status:** PASS (offline)

**Description:** Generate a CSV and compare the returned bytes with its stored S3 copy.

**Result:** The CSV tool ran and the saved copy matched the bytes read from storage.

## Earlier versions

These results describe previous scripts and configurations.

### 02_media/local_images.py

**Status:** PASS

**Description:** LocalMediaStorage offload. Sends image bytes and a URL-only image, then repeats with `persist_remote_urls=True`. Ran with `OpenAIResponses(id="gpt-5.5")`.

**Result:** Exit 0. Content media offloaded to `./tmp/media_storage` (2 files), URL-only media correctly skipped by default, and downloaded+stored when `persist_remote_urls=True`.

---

### 02_media/s3_images.py

**Status:** PASS

**Description:** S3MediaStorage offload against a real AWS S3 bucket (`MEDIA_S3_BUCKET`, no `AWS_ENDPOINT_URL`). Ran with `OpenAIResponses(id="gpt-5.5")`.

**Result:** Exit 0. Three vision responses returned; 2 content-addressed objects uploaded under `agno/media/` (65129 bytes each, matching the source hash), URL-only media skipped by default. The persisted run holds a `media_reference`, not base64.

---

### 02_media/s3_follow_up.py

**Status:** PASS

**Description:** Multi-turn reuse with S3MediaStorage against a real AWS bucket (`MEDIA_S3_BUCKET`). Turn 1 sends an image; turn 2 asks about it without re-attaching it. Ran with `OpenAIResponses(id="gpt-5.5", store=False)` so history stays client-side.

**Result:** Exit 0, both turns answered about the same image, no offload-failure warning. Turn 1 uploaded one object (113255 bytes) under the session-scoped key `multiturn-session-<media_id>-<hash>.jpg` and sent 151008 base64 chars to the model. Instrumenting the outbound request shows turn 2 carries one `input_image` holding a freshly presigned S3 URL — 0 base64 chars and 0 `download()` calls, so the model reads the object from S3 directly. The run row stays at 2897 bytes with a `media_reference` and no base64.

---

### 02_media/gcs_images.py

**Status:** PASS

**Description:** GCSMediaStorage offload with application-default credentials.

**Result:** Objects uploaded under `agno/media/`; the persisted run holds a `media_reference` with backend `gcs`. ADC cannot sign URLs, so the reference stores no URL and AgentOS streams the bytes instead.

---

### 02_media/delete_s3_media.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Two sessions each offload the same image to a real S3 bucket (`MEDIA_S3_BUCKET`, prefix `agno/media_delete/`). One is deleted without the flag, the other with `delete_media=True`. Ran with `OpenAIResponses(id="gpt-5.5")`.

**Result:** Exit 0. Two objects in S3 after the runs; deleting the first session without the flag left both; deleting the second with `delete_media=True` swept only its own object, leaving one — the deliberate orphan from the un-flagged delete, which the example prints by key.

---

### 02_media/s3_caption_workflow.py

**Status:** PASS

**Test mode:** LIVE

**Description:** A workflow offloads both the image passed to `workflow.run(images=...)` and the image a step's agent produced, to a real S3 bucket (`MEDIA_S3_BUCKET`). Ran with `OpenAIResponses(id="gpt-5.5")`.

**Result:** Exit 0. The run row carried a MediaReference with `inline bytes: None`; the object was 65129 bytes in the bucket.

---

### 02_media/s3_generate_csv.py

**Status:** PASS

**Test mode:** LIVE

**Description:** `FileGenerationTools` generates a CSV, media storage offloads it to a real S3 bucket, and the example reads it back with `get_content_bytes(storage=...)` and mints a link with `get_url(storage=...)`. Ran with `OpenAIResponses(id="gpt-5.5")`.

**Result:** Exit 0. The row kept only a reference (`inline bytes: None`); the read-back returned 93 bytes with the correct first line, and `get_url` returned a real presigned S3 URL.

---
