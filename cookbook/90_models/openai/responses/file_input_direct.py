"""Attach one file to a Responses request using bytes, a PDF URL or a local path."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import File

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--url", action="store_true", help="Send a public research paper URL."
    )
    source.add_argument(
        "--pdf", type=Path, help="Send a local PDF that you can share with OpenAI."
    )
    options = parser.parse_args()

    if options.url:
        attachment = File(url="https://arxiv.org/pdf/1706.03762")
        prompt = "Summarize the key contribution of this paper in two sentences."
    elif options.pdf:
        if not options.pdf.is_file() or options.pdf.suffix.lower() != ".pdf":
            parser.error("Provide a path to an existing PDF file.")
        attachment = File(filepath=options.pdf, mime_type="application/pdf")
        prompt = "List three key points from this PDF."
    else:
        rows = b"name,role,team\nAlice,Engineer,Platform\nBob,Designer,Product\nCharlie,PM,Product"
        attachment = File(content=rows, filename="team.csv", mime_type="text/csv")
        prompt = "Group the people by team and include their roles."

    agent = Agent(model="openai:gpt-6.1-terra")
    agent.print_response(prompt, files=[attachment], stream=True)
