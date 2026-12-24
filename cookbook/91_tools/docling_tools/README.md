# Convert documents with Docling

Use the local Agno checkout and install `docling` in your environment. Run these examples from the repository root so the scripts can find [the bundled files](../../07_knowledge/testing_resources/README.md). Docling may download models on first use.

## Inspect a conversion

```bash
python cookbook/91_tools/docling_tools/paths.py
python cookbook/91_tools/docling_tools/run.py
python cookbook/91_tools/docling_tools/run.py --sample markdown --format json
```

The first command lists the sample names and paths using only Python. The second lists parsers, converts an HTML menu to Markdown and exports the same menu from Markdown to JSON. The last converts the coffee guide. Look for the heading and drink names inside the JSON.

Use `--sample` to select one file. Run `run.py --help` for file types and export formats. For example, try `--sample pdf --format html_split_page` to see page boundaries. Video transcription is opt-in with `--sample video`. It defaults to WebVTT and requires FFmpeg, a compatible speech backend and Docling's video support.

## Ask a question

Install `openai` and set `OPENAI_API_KEY`. This example sends the file path and retrieved coffee guide to OpenAI and may incur charges.

```bash
python cookbook/91_tools/docling_tools/basic_examples.py
```

The agent has one conversion tool. Look for equal parts espresso, milk and foam in a 6 oz cappuccino compared with a thinner layer of foam in an 8–12 oz latte.

## Read a PDF with OCR

Install `easyocr` and run the local conversion. This example needs no model API key.

```bash
python cookbook/91_tools/docling_tools/ocr_example.py
```

Look for headings in the first 800 characters. Try switching `pdf_force_full_page_ocr` off and compare the extracted text. To load converted documents into a knowledge base, see the [Docling reader examples](../../07_knowledge/05_integrations/readers/docling/README.md).
