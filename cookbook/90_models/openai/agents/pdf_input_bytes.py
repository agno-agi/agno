"""Summarize a PDF by passing its bytes and original filename."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import File

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("document", type=Path, help="A local PDF document")
    document = parser.parse_args().document
    if (
        not document.is_file()
        or document.suffix.lower() != ".pdf"
        or not document.stat().st_size
    ):
        parser.error("Provide a nonempty local PDF file.")

    agent = Agent(model="openai:gpt-6.1-terra")
    reply = agent.run(
        "Give two key points from this PDF. Include a page reference for each.",
        files=[
            File(
                content=document.read_bytes(),
                filename=document.name,
                mime_type="application/pdf",
            )
        ],
    )
    reply.raise_for_status()
    print(reply.content)
