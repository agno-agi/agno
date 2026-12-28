# Media checks

## 28 December 2026

Each script ran twice with SQLite, simulated model replies, Moto for S3 and a simulated Google Cloud Storage client. No remote objects were created or deleted. The three image upload examples also retained HTTPS URLs by default and stored the simulated download with `--persist-url`. Invalid CLI inputs were rejected before any calls.

### local_images.py

**Status:** PASS (offline)

**Description:** Inspect how LocalMediaStorage handles image bytes and optional URLs.

**Result:** The stored bytes matched the sample. A failed upload and a failed model request each surfaced an error.

### s3_images.py

**Status:** PASS (offline)

**Description:** Inspect how S3MediaStorage handles image bytes and optional URLs.

**Result:** An S3 download matched the sample PNG.

### gcs_images.py

**Status:** PASS (offline)

**Description:** Inspect how GCSMediaStorage handles image bytes and optional URLs.

**Result:** The Google Cloud Storage client received the original PNG bytes.

### s3_follow_up.py

**Status:** PASS (offline)

**Description:** Verify the S3 upload before asking about the image in a second turn.

**Result:** The first image round-tripped before the second request.

### delete_s3_media.py

**Status:** PASS (offline)

**Description:** Compare two session deletions using a new S3 prefix reserved for this run.

**Result:** The CLI rejected a missing opt-in. With the flag, two objects survived default deletion and one remained after cleanup.

### s3_caption_workflow.py

**Status:** PASS (offline)

**Description:** Inspect the S3 reference for the image in a two-step caption workflow.

**Result:** Both steps ran and the workflow stored an image reference.

### s3_generate_csv.py

**Status:** PASS (offline)

**Description:** Generate a CSV and compare the returned bytes with its stored S3 copy.

**Result:** The CSV tool produced a file that matched the bytes downloaded from the simulated bucket.
