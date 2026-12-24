"""List the bundled Docling samples relative to this checkout."""

from pathlib import Path

SAMPLES = {
    "markdown": "coffee.md",
    "pdf": "cv_1.pdf",
    "docx": "project_proposal.docx",
    "html": "company_info.html",
    "xml": "patent_sample.xml",
    "xlsx": "sample_products.xlsx",
    "pptx": "ai_presentation.pptx",
    "image": "restaurant_invoice.png",
    "video": "agno_description.mp4",
}


def sample_path(sample: str) -> Path:
    resources = Path(__file__).resolve().parents[2] / "07_knowledge/testing_resources"
    return resources / SAMPLES[sample]


if __name__ == "__main__":
    for sample in SAMPLES:
        print(f"{sample:10} {sample_path(sample)}")
