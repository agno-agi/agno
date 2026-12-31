"""Use Exa search with Groq and save a short report in a new directory."""

from datetime import date, timedelta
from os import getenv
from pathlib import Path
from tempfile import mkdtemp

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.groq import Groq
    from agno.tools.exa import ExaTools

    if not getenv("GROQ_API_KEY") or not getenv("EXA_API_KEY"):
        raise SystemExit("Set GROQ_API_KEY and EXA_API_KEY before running.")

    report = Path(mkdtemp(prefix="agno-research-")) / "report.md"
    agent = Agent(
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[
            ExaTools(
                start_published_date=(date.today() - timedelta(days=90)).isoformat(),
                type="auto",
                enable_get_contents=False,
                enable_find_similar=False,
                enable_answer=False,
            )
        ],
        instructions="""\
Search for urban cooling projects in two cities, using one query per city.
Compare the sources and write a short report with links to the evidence.
Flag any claims that the sources disagree about.
""",
        tool_call_limit=2,
        save_response_to_file=str(report),
    )

    response = agent.run("How are cities using trees to cool public spaces?")
    response.raise_for_status()
    print(response.content)
    if not report.is_file():
        raise RuntimeError(f"Could not save the report to {report}.")
    print("Report saved to", report)
