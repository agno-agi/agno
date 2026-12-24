"""Use a temporary Anthropic file ID to analyze a sample CV."""

from pathlib import Path

from agno.agent import Agent
from agno.media import File
from agno.models.anthropic import Claude

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[2]
    path = cookbook / "11_knowledge/testing_resources/cv_1.pdf"

    model = Claude(id="claude-sonnet-4-6", betas=["files-api-2025-04-14"])
    agent = Agent(model=model)
    files = model.get_client().beta.files
    uploaded = files.upload(file=path)
    try:
        reply = agent.run(
            "Summarize the candidate's work experience and name two skills supported by the PDF.",
            files=[File(external=uploaded)],
        )
        reply.raise_for_status()
        print(reply.content)
    finally:
        files.delete(uploaded.id)
