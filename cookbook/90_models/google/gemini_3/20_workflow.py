"""Research in parallel, stop on thin analysis and check reports with claims."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.google import Gemini
from agno.tools.websearch import WebSearchTools
from agno.workflow import Condition, Parallel, Step, StepInput, StepOutput, Workflow


def quality_gate(step_input: StepInput) -> StepOutput:
    """Require at least 200 characters before sending analysis to the writer."""
    content = str(step_input.previous_step_content or "").strip()
    if len(content) < 200:
        return StepOutput(
            content="Analysis too short to publish.", stop=True, success=False
        )
    return StepOutput(content=content)


def needs_fact_check(step_input: StepInput) -> bool:
    """Look for common markers of quantitative or attributed claims."""
    content = str(step_input.previous_step_content or "").lower()
    return any(
        word in content
        for word in (
            "study",
            "research",
            "percent",
            "%",
            "million",
            "billion",
            "according",
        )
    )


def build_research_pipeline(db: SqliteDb) -> Workflow:
    web = Agent(
        name="News Researcher",
        model=Gemini(id="gemini-3.7-flash", search=True),
        instructions="Find two recent announcements and cite the original sources.",
        add_datetime_to_context=True,
    )
    background = Agent(
        name="Background Researcher",
        model=Gemini(id="gemini-3.7-flash"),
        tools=[WebSearchTools()],
        instructions="Search for historical context and link to your sources.",
    )
    analyst = Agent(
        name="Analyst",
        model=Gemini(id="gemini-3.1-pro-preview"),
        instructions="Compare both sets of findings in two paragraphs, citing the evidence.",
    )
    writer = Agent(
        name="Report Writer",
        model=Gemini(id="gemini-3.1-pro-preview"),
        instructions="Write a short report with attribution for each claim.",
    )
    checker = Agent(
        name="Fact Checker",
        model=Gemini(id="gemini-3.7-flash", search=True),
        instructions="Search for evidence and return the corrected report with sources.",
    )
    return Workflow(
        id="gemini-research-pipeline",
        name="Research Pipeline",
        db=db,
        steps=[
            # Parallel accepts individual steps, but its type signature expects lists.
            Parallel(
                "Research",
                Step(name="web_research", agent=web),  # type: ignore[arg-type]
                Step(name="deep_research", agent=background),  # type: ignore[arg-type]
            ),
            Step(name="analysis", agent=analyst),
            Step(name="quality_gate", executor=quality_gate),
            Step(name="report", agent=writer),
            Condition(
                name="fact_check_gate",
                evaluator=needs_fact_check,
                steps=[Step(name="fact_check", agent=checker)],
            ),
        ],
    )


if __name__ == "__main__":
    from _db import lesson_db

    with lesson_db() as db:
        pipeline = build_research_pipeline(db)
        pipeline.print_response(
            "How are libraries making maps searchable?", stream=True
        )
