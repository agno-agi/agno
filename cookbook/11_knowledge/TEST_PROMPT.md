# Verify a Knowledge example

Choose the lesson you changed. Read [the overview](README.md), its folder's setup and the script before running it. Work from the repository root with the local Agno checkout installed. Leave the archive and unselected integrations alone.

## Start offline

```bash
.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py
.venv/bin/python cookbook/11_knowledge/00_quickstart/inspect_passages.py
.venv/bin/python cookbook/11_knowledge/02_building_blocks/chunking_strategies.py
```

The tests stand in for providers to check imports, selected script behavior and cleanup. Look for the cold brew time in the larger matching passage only. The last command runs three real chunking strategies on the bundled coffee guide. Look for a chunk count and sample text for each. The default run needs neither a database nor a model key.

## Verify the selected lesson

- Check the expected result and required packages in its README. For example, the first two getting-started lessons use Qdrant in memory. They still need `OPENAI_API_KEY` for embeddings and answers. Cohere reranking examples also use `COHERE_API_KEY`.
- Confirm the requested scope covers any model charges, downloads, uploads or persistent data. Use development credentials and disposable services. Start only the service the selected example needs. A Pinecone index, cloud files, a local model cache or a DocsKnowledge catalog can outlive the script.
- Run one script at a time. Inspect its output and logs. Confirm that retrieval returns the expected data, that reranking produces scores where requested and that isolated users see only their own and shared content. A successful process exit alone does not verify the result.
- For a server example, verify one relevant request and stop the process you started. Check which resources remain. Avoid deleting data you did not create.

## Record evidence

Update the nearest `TEST_LOG.md` with the date, relative path, status, what you exercised and what you observed. Mark offline checks separately from live runs. Use **PASS** for a verified result, **FAIL** for an unexpected result and **SKIP** for an unavailable prerequisite. State any untested provider or missing dependency. Leave out credentials and private document contents.
