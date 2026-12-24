"""Summarize a sample CV from PDF bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import File
from agno.models.anthropic import Claude

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[2]
    pdf_path = cookbook / "11_knowledge/testing_resources/cv_1.pdf"

    agent = Agent(model=Claude(id="claude-sonnet-4-6"))

    response = agent.run(
        "Summarize the candidate's work experience and name two skills supported by the PDF.",
        files=[
            File(
                content=pdf_path.read_bytes(),
                mime_type="application/pdf",
                filename=pdf_path.name,
            )
        ],
    )
    response.raise_for_status()
    print(response.content)
    if response.citations:
        print(response.citations)
