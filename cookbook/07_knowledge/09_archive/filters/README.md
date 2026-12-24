# Archived filtering examples

These examples show how metadata affects retrieval. Start with
[the filtering building block](../../02_building_blocks/04_filtering.py) for a
general introduction. Check each archived script's storage settings before
running it against a development database.

## Try Elasticsearch

Install `elasticsearch[async]`, set `OPENAI_API_KEY` and run from the repository root.

```bash
./cookbook/scripts/run_elasticsearch.sh
.venv/bin/python cookbook/07_knowledge/09_archive/filters/filtering_elasticsearch.py
```

The script downloads five sample CVs and compares the owners returned by each
filter. It uses OpenAI for embeddings and an agent answer. Each run creates a
new `filtering-cv-<id>` index and attempts to remove it afterward. Downloaded
samples remain on disk.
