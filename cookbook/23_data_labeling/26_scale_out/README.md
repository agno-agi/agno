# Label a batch of reviews

Use [one sentiment agent](_reviews.py) to label the same 30 reviews three ways. Each script limits concurrency to eight requests. A failed or malformed response gets up to two retries.

## Run

Install `agno google-genai` and set `GOOGLE_API_KEY`. These commands make paid requests to Gemini. Run from the repository root.

### Measure throughput

```bash
python cookbook/23_data_labeling/26_scale_out/label_concurrently.py
```

Compare elapsed time with the sum of the individual request durations. This estimates how long one request at a time would take. Try reducing `CONCURRENCY` in [_reviews.py](_reviews.py) to two.

### Resume a batch

```bash
python cookbook/23_data_labeling/26_scale_out/resumable.py
```

Each completed review adds one line to `data/generated/labels.jsonl`. The first pass processes 15 rows. The second skips those 15 and labels the rest. Run the file again to see both passes skip all saved work.

Before sending requests, the script checks that saved IDs are unique, the text still matches and each label is valid. To start a new dataset or change the instructions, choose a fresh `CHECKPOINT_PATH`. Keep a separate file for each labeling job.

**Example rows**

Rows written by `resumable.py` (the output file doubles as the checkpoint,
so `id` is the resume key):

```json
{"id": "r01", "text": "Absolutely love this blender, it crushes ice in seconds.", "label": "positive"}
{"id": "r15", "text": "Returned it immediately, the fan noise is unbearable.", "label": "negative"}
{"id": "r21", "text": "The box contains the charger, a cable, and a manual.", "label": "neutral"}
```

### Estimate cost

```bash
python cookbook/23_data_labeling/26_scale_out/with_cost_tracking.py
```

This runs a fresh batch and uses the successful responses to project costs for 100,000 rows. The Gemini adapter reports reasoning tokens separately from output tokens. The example prices both at the same rate. If any row lacks usage, the script skips the projection.

Replace the sample rates and batch discount with your provider's terms. The estimate excludes failed attempts. A retry can still incur charges.
