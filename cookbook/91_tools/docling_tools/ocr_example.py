"""Extract text from a local PDF with full-page OCR and preview the Markdown."""

if __name__ == "__main__":
    from agno.tools.docling import DoclingTools
    from paths import sample_path

    tools = DoclingTools(
        pdf_enable_ocr=True,
        pdf_ocr_engine="easyocr",
        pdf_ocr_lang=["pt", "en"],
        pdf_force_full_page_ocr=True,
        pdf_enable_table_structure=True,
        pdf_enable_picture_description=False,
        pdf_document_timeout=120.0,
    )
    markdown = tools.convert_to_markdown(str(sample_path("pdf")))
    if not markdown.strip() or markdown.startswith("Error converting document:"):
        raise RuntimeError(markdown or "Docling returned no content.")
    print(markdown[:800])
