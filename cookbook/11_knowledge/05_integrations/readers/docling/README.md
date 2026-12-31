# Convert documents with Docling

Install the local Agno checkout and `docling`. Docling may download models and cache them on the first conversion. The audio example also needs `ffmpeg` on your path and a speech backend such as `openai-whisper`.

Run from the repository root. Check [available formats and audio dependencies](check_formats.py), then compare Markdown, JSON, HTML and DocTags previews of the same PDF.

```bash
python cookbook/11_knowledge/05_integrations/readers/docling/check_formats.py
python cookbook/11_knowledge/05_integrations/readers/docling/docling_pdf.py
```

| Example | What to try |
| --- | --- |
| [PDF exports](docling_pdf.py) | Add `--remote` to read a recipe PDF and the Docling paper. |
| [Input types](docling_input_types.py) | Compare a path, string and named memory buffer. Add `--remote` to fetch a recipe PDF. |
| [Office documents](docling_documents.py) | Compare presentation slides, a proposal and a Word template. |
| [Images](docling_images.py) | Compare text and Markdown from the two invoice images. |
| [Markup](docling_markup.py) | Inspect a patent, LaTeX paper and HTML page. |
| [Audio](docling_audio.py) | Look for timestamps in the WebVTT export. |
| [Product catalog](docling_xlsx.py) | Ask an agent about products priced under $100. |

Only the product catalog example calls OpenAI. It sends the converted spreadsheet for embedding and uses a model to answer the question. Install `openai` and `qdrant-client`, set `OPENAI_API_KEY` and expect API charges. The Qdrant index lasts one run.
