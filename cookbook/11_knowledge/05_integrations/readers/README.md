# Read files before indexing

[Documents](read_documents.py) and [structured data](read_structured_data.py) work offline. Install the local Agno checkout plus `pypdf`, `openpyxl` and `aiofiles`. Run from the repository root.

```bash
python cookbook/11_knowledge/05_integrations/readers/read_documents.py
python cookbook/11_knowledge/05_integrations/readers/read_structured_data.py
```

Look for Jordan Mitchell and the product rows in the first preview. The second example shows how the CSV header adds an extra chunk compared with JSON. Add a row to both inputs to see how chunking changes.

[Web sources](read_web_sources.py) fetches one Agno page and a recipe PDF, indexes them in memory, then asks an agent about each source. Install `beautifulsoup4`, `openai` and `qdrant-client` as well. Set `OPENAI_API_KEY`. Embeddings and model calls are billable.

```bash
python cookbook/11_knowledge/05_integrations/readers/read_web_sources.py
```

See [Docling](docling/README.md) to preview presentation slides, images, transcriptions and other formats.

## Ask an agent about a document

Install `chromadb` and `openai` and set `OPENAI_API_KEY`. Chroma runs in
memory. OpenAI receives the extracted text and queries for embedding
and generation. Charges can apply. The examples print the number of
indexed chunks, the search query and the answer.

### Read a local recipe book

Choose a small text PDF with a Massaman curry recipe. You can save
[Thai Recipes](https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf)
as `recipes.pdf`. Install `pypdf` for the page reader. Use `--question`
to ask about a different recipe.

```bash
python cookbook/11_knowledge/05_integrations/readers/search_pdf.py recipes.pdf
python cookbook/11_knowledge/05_integrations/readers/search_pdf.py recipes.pdf --async
```

The [PDF example](search_pdf.py) includes two optional modes. Install
`chonkie==1.7.0` for semantic chunking. It compares sentences across
page boundaries using OpenAI embeddings, which can increase costs.
Install `docling` to convert the PDF to Markdown. The first conversion
can download model files.

```bash
python cookbook/11_knowledge/05_integrations/readers/search_pdf.py recipes.pdf --semantic
python cookbook/11_knowledge/05_integrations/readers/search_pdf.py recipes.pdf --docling
```

### Compare Markdown chunks

The [Markdown example](search_markdown.py) reads the bundled coffee guide.
For the second command, install `"unstructured<0.18.31"` and `markdown`.
Compare the counts. The heading mode gives each drink its own section.

```bash
python cookbook/11_knowledge/05_integrations/readers/search_markdown.py
python cookbook/11_knowledge/05_integrations/readers/search_markdown.py --headings
```

### Fetch text online

The [llms.txt example](read_llms_txt.py) uses `beautifulsoup4` and reads
the Agno index and up to three linked pages on the same host. The
[YouTube example](read_youtube.py) uses `youtube-transcript-api` and reads
only the transcript. Captions and network access must be available.

```bash
python cookbook/11_knowledge/05_integrations/readers/read_llms_txt.py
python cookbook/11_knowledge/05_integrations/readers/read_youtube.py
```

## Read a small website

Install `beautifulsoup4` and run [read_website.py](read_website.py) with network access.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/readers/read_website.py
```

The reader starts at the Agno docs, limits requests to `docs.agno.com` and prints a URL and character count for each page it reads. Change `max_links` to 1 to inspect just the starting page.
