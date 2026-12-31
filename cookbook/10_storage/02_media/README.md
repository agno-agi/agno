# Store media

Run from the repository root in the [demo environment](../README.md). The scripts below send the [sample diagram](../../04_workflows/assets/step_io_flow.png) or a file request to OpenAI. They need `openai`, `sqlalchemy` and `OPENAI_API_KEY`. To use another PNG, set `MEDIA_IMAGE_PATH` to a file you can share. Session rows stay in `tmp/storage/media.db` except for the deletion example, which uses in-memory SQLite. If an upload fails, a row may still contain the original inline bytes.

```bash
.venvs/demo/bin/python cookbook/10_storage/02_media/local_images.py
```

Inspect the storage key and byte count. [Local storage](local_images.py) writes under `tmp/storage/media/`. For the local, S3 or GCS example, try `--url` with a trusted public HTTPS image. Add `--persist-url` to download and store a copy. Do not use private or signed links.

## Cloud setup

Use an existing, private test bucket. Object operations and model requests can incur charges. Objects under `cookbook/media/<session_id>/` remain after each run. Keep session data and any signed links private.

- For S3, install `boto3`, use an AWS profile or role with object read and write access, set `MEDIA_S3_BUCKET` and configure your region with `AWS_REGION` or your profile.
- For GCS, install `google-cloud-storage`, set `MEDIA_GCS_BUCKET` and configure Application Default Credentials with object read and write access. Set `GCP_PROJECT` if needed. Generating signed links may require signing credentials.

| Example | What to inspect |
| --- | --- |
| [S3 upload](s3_images.py) | The object key and size stored in the session |
| [Second turn](s3_follow_up.py) | Downloaded bytes match the first image before the follow-up question |
| [GCS upload](gcs_images.py) | The GCS reference after a successful upload |
| [Caption workflow](s3_caption_workflow.py) | The stored image reference after two text-producing steps |
| [CSV generation](s3_generate_csv.py) | A byte-for-byte copy under `tmp/storage/<session_id>/planets.csv` |

## Deletion example

[Session deletion](delete_s3_media.py) requires the explicit `--delete-example` flag plus permission to list the example prefix and delete S3 objects. It creates two fresh sessions and images under a unique `cookbook/delete-demo/` prefix, deletes both sessions and requests object cleanup only for the second one. Expect two objects after default deletion and one after the sweep. Cleanup is best effort. Check the printed prefix for remaining objects, including earlier versions if the bucket uses versioning.

## Upgrade before enabling media storage

A stored reference changes the shape of media inside an existing column. Older readers may require a URL, path or inline bytes and can reject an entire session list when one row contains only a reference. Upgrade all readers before enabling media storage. Once you write references, rolling back to an older reader can make those rows unreadable.

See the [test log](TEST_LOG.md) for local coverage and service gaps.
