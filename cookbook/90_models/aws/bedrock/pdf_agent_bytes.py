"""Summarize a sample CV from PDF bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import File
from agno.models.aws import AwsBedrock

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    pdf_path = cookbook / "11_knowledge/testing_resources/cv_1.pdf"

    agent = Agent(model=AwsBedrock(id="amazon.nova-pro-v1:0"))

    agent.print_response(
        "Summarize the candidate's work experience and name two skills supported by the PDF.",
        files=[
            File(
                content=pdf_path.read_bytes(),
                mime_type="application/pdf",
                format="pdf",
                name="Sample CV",
            )
        ],
    )
