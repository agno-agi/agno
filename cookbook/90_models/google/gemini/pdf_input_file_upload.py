"""Upload a local PDF file to Gemini and remove it after use."""

from pathlib import Path
from time import sleep

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import File
from agno.models.google import Gemini
from google.genai.types import FileState

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    path = cookbook / "11_knowledge/testing_resources/cv_1.pdf"

    model = Gemini(id="gemini-3.7-flash")
    agent = Agent(model=model, db=InMemoryDb(), add_history_to_context=True)
    files = model.get_client().files
    uploaded = files.upload(file=path)
    if not uploaded.name:
        raise RuntimeError("Gemini returned no file name.")

    name = uploaded.name
    try:
        for _ in range(30):
            if uploaded.state != FileState.PROCESSING:
                break
            sleep(1)
            uploaded = files.get(name=name)
        if uploaded.state != FileState.ACTIVE:
            raise RuntimeError(f"Upload did not become active ({uploaded.state}).")

        reply = agent.run(
            "Summarize the candidate's work experience and name two skills supported by the PDF.",
            files=[File(external=uploaded)],
        )
        reply.raise_for_status()
        print(reply.content)
        reply = agent.run(
            "Which interview question would help verify the first skill you listed?"
        )
        reply.raise_for_status()
        print(reply.content)
    finally:
        files.delete(name=name)
