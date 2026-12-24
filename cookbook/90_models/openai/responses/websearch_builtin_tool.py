"""Search with OpenAI and save the news summary in a new temporary folder."""

from pathlib import Path
from tempfile import mkdtemp

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.file import FileTools

if __name__ == "__main__":
    output_dir = Path(mkdtemp(prefix="agno-news-"))

    agent = Agent(
        model=OpenAIResponses(id="gpt-5.6-luna"),
        tools=[
            {"type": "web_search_preview"},
            FileTools(base_dir=output_dir, include_tools=["save_file"]),
        ],
        instructions="Save the results to a file with a relevant name.",
    )

    agent.print_response("What is happening in France?")

    print(f"Output folder: {output_dir}")
