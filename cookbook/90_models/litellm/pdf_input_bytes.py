"""Summarize a sample CV from PDF bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import File

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    cookbook = Path(__file__).resolve().parents[2]
    pdf_path = cookbook / "11_knowledge/testing_resources/cv_1.pdf"

    agent = Agent(model=LiteLLM(id="openai/gpt-5.6-luna", temperature=None, top_p=None))

    agent.print_response(
        "Summarize the candidate's work experience and name two skills supported by the PDF.",
        files=[
            File(
                content=pdf_path.read_bytes(),
                mime_type="application/pdf",
                filename=pdf_path.name,
            )
        ],
    )
