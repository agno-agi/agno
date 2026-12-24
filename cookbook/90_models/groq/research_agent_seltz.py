"""Use Seltz search with Groq and save a short report in a new directory."""

from pathlib import Path
from tempfile import mkdtemp

from agno.agent import Agent
from agno.models.groq import Groq
from agno.tools.seltz import SeltzTools

if __name__ == "__main__":
    report = Path(mkdtemp(prefix="agno-research-")) / "report.md"
    agent = Agent(
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[SeltzTools(max_results=10, show_results=True)],
        instructions="""\
Run three searches using different keywords.
Compare the sources and write a short report with links to the evidence.
Flag any claims that the sources disagree about.
""",
        save_response_to_file=str(report),
    )

    agent.print_response(
        "How are cities using trees to cool public spaces?", stream=True
    )
    if report.is_file():
        print("Report saved to", report)
