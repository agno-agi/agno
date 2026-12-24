"""
Research Workflow - A Deterministic Research Pipeline
=====================================================

A Team decides how to coordinate; a Workflow runs the same ordered steps
every time. This pipeline always: (1) gathers sources with Parallel Search
and Extract, then (2) synthesizes a cited brief from what it found.

Use a workflow when you want a repeatable, auditable research process.

Prerequisites:
- pip install parallel-web
- Set PARALLEL_API_KEY and OPENAI_API_KEY.
"""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.tools.parallel import ParallelTools
    from agno.workflow.step import Step
    from agno.workflow.workflow import Workflow

    # Step 1: gather raw material from the web.
    source_gatherer = Agent(
        name="Source Gatherer",
        model="openai:gpt-6.1-terra",
        tools=[ParallelTools(enable_search=True, enable_extract=True)],
        instructions="""\
Search the web for the topic and gather the most relevant sources.
Return key facts as bullet points, each with its source URL.
""",
    )

    # Step 2: turn the raw material into a clean, cited brief.
    report_writer = Agent(
        name="Report Writer",
        model="openai:gpt-6.1-terra",
        instructions="""\
Write a concise research brief from the gathered sources.
Keep every claim tied to a source URL.
""",
    )

    research_pipeline = Workflow(
        name="Research Pipeline",
        description="Gather sources, then synthesize a cited research brief.",
        db=SqliteDb(db_file="tmp/parallel_workflow.db"),
        steps=[
            Step(name="Gather Sources", agent=source_gatherer),
            Step(name="Write Brief", agent=report_writer),
        ],
    )

    research_pipeline.print_response(
        input="How are AI agents changing web search in 2026?",
    )
