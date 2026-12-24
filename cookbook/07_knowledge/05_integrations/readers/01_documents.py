"""Preview text and spreadsheet rows before indexing a PDF and an Excel workbook."""

from pathlib import Path

from agno.knowledge.reader.excel_reader import ExcelReader

if __name__ == "__main__":
    from agno.knowledge.reader.pdf_reader import PDFReader

    samples = Path(__file__).resolve().parents[2] / "testing_resources"
    resume = PDFReader().read(samples / "cv_1.pdf")
    products = ExcelReader().read(samples / "sample_products.xlsx")

    for label, documents in [("Resume", resume), ("Products", products)]:
        if not documents:
            raise SystemExit(f"No content extracted from {label}.")
        print(f"{label} — {len(documents)} chunks")
        print("\n".join(doc.content for doc in documents[:3])[:400])
