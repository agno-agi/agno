"""Ask about a PDF already uploaded to OpenAI using its file ID."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.media import File

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("file_id", help="The OpenAI file ID of an existing PDF")
    file_id = parser.parse_args().file_id
    if (
        not file_id.startswith("file-")
        or not file_id[5:].strip()
        or any(char.isspace() for char in file_id)
    ):
        parser.error("Provide an existing PDF file ID starting with file-.")

    agent = Agent(model="openai:gpt-6.1-terra")
    reply = agent.run(
        "Give the document title and one question this PDF can answer.",
        files=[File(id=file_id)],
    )
    reply.raise_for_status()
    print(reply.content)
