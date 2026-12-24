# Read files before indexing

[Documents](01_documents.py) and [structured data](02_data.py) work offline. Install the local Agno checkout plus `pypdf`, `openpyxl` and `aiofiles`. Run from the repository root.

```bash
python cookbook/11_knowledge/05_integrations/readers/01_documents.py
python cookbook/11_knowledge/05_integrations/readers/02_data.py
```

Look for Jordan Mitchell and the product rows in the first preview. The second example shows how the CSV header adds an extra chunk compared with JSON. Add a row to both inputs to see how chunking changes.

[Web sources](03_web.py) fetches one Agno page and a recipe PDF, indexes them in memory, then asks an agent about each source. Install `beautifulsoup4`, `openai` and `qdrant-client` as well. Set `OPENAI_API_KEY`. Embeddings and model calls are billable.

```bash
python cookbook/11_knowledge/05_integrations/readers/03_web.py
```

See [Docling](docling/README.md) to preview presentation slides, images, transcriptions and other formats.
