"""Use Exa search with Groq and save a short report in a new directory."""

from datetime import date, timedelta
from pathlib import Path
from tempfile import mkdtemp

from agno.agent import Agent
from agno.models.groq import Groq
from agno.tools.exa import ExaTools

if __name__ == "__main__":
    report = Path(mkdtemp(prefix="agno-research-")) / "report.md"
    agent = Agent(
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[
            ExaTools(
                start_published_date=(date.today() - timedelta(days=90)).isoformat(),
                type="keyword",
            )
        ],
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
