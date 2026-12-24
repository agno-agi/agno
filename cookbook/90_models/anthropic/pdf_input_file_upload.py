"""Use a temporary Anthropic file ID to analyze a sample CV."""

from pathlib import Path

from agno.agent import Agent
from agno.media import File
from agno.models.anthropic import Claude

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[2]
    path = cookbook / "07_knowledge/testing_resources/cv_1.pdf"

    model = Claude(id="claude-opus-4-20250514", betas=["files-api-2025-04-14"])
    agent = Agent(model=model)
    files = model.get_client().beta.files
    uploaded = files.upload(file=path)
    try:
        agent.print_response(
            "Summarize the candidate's work experience and name two skills supported by the PDF.",
            files=[File(external=uploaded)],
        )
    finally:
        files.delete(uploaded.id)
