"""Search with OpenAI and save the news summary in a new temporary folder."""

from pathlib import Path
from tempfile import mkdtemp

from agno.agent import Agent
from agno.tools.file import FileTools

if __name__ == "__main__":
    output_dir = Path(mkdtemp(prefix="agno-news-"))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            {"type": "web_search_preview"},
            FileTools(base_dir=output_dir, include_tools=["save_file"]),
        ],
        instructions="""\
Use web search to identify three recent stories.
Save the headlines, dates and source links to news.md with save_file.
""",
    )

    response = agent.run("What is happening in France?")
    response.raise_for_status()
    report = output_dir / "news.md"
    if not report.is_file() or not report.stat().st_size:
        raise RuntimeError("No news report was saved. Check the tool calls.")
    print(response.content)
    print("Saved report:", report)
