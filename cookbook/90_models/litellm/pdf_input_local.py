"""Summarize work experience from a local PDF."""

from pathlib import Path

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import File

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    cookbook = Path(__file__).resolve().parents[2]
    pdf_path = cookbook / "11_knowledge/testing_resources/cv_1.pdf"

    agent = Agent(
        model=LiteLLM(id="openai/gpt-5.6-luna", temperature=None, top_p=None),
        db=InMemoryDb(),
        add_history_to_context=True,
    )

    agent.print_response(
        "Summarize the candidate's work experience and name two skills supported by the PDF.",
        files=[File(filepath=pdf_path)],
    )
    agent.print_response(
        "Which interview question would help verify the first skill you listed?"
    )
