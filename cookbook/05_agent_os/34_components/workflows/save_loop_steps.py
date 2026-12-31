"""Restore a loop with its stopping rule and research tools."""

from argparse import ArgumentParser
from typing import List

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Loop, Step, StepOutput, Workflow, get_workflow_by_id

db = SqliteDb(db_file="tmp/save_loop_steps.db", id="save_loop_steps-db")

research_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="Research Agent",
    instructions="Research the given topic thoroughly using available tools",
    tools=[HackerNewsTools(), WebSearchTools()],
)

summary_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="Summary Agent",
    instructions="Summarize the research findings into a concise report",
)


# End condition function (will be serialized by name and restored via registry)
def check_research_complete(outputs: List[StepOutput]) -> bool:
    """Returns True to break the loop, False to continue."""
    if not outputs:
        return False

    for output in outputs:
        if output.content and len(output.content) > 500:
            print(f"Loop: Research complete - found {len(output.content)} chars")
            return True

    print("Loop: Research incomplete - continuing")
    return False


registry = Registry(
    tools=[HackerNewsTools(), WebSearchTools()],
    name="Loop Workflow Registry",
    functions=[check_research_complete],
)

research_step = Step(
    name="ResearchStep",
    description="Research the topic using HackerNews and web search",
    agent=research_agent,
)

summarize_step = Step(
    name="SummarizeStep",
    description="Summarize all research findings",
    agent=summary_agent,
)

workflow = Workflow(
    name="Loop Research Workflow",
    description="Research a topic in a loop until sufficient content is gathered",
    steps=[
        Loop(
            name="ResearchLoop",
            description="Loop through research until end condition is met",
            steps=[research_step],
            end_condition=check_research_complete,
            max_iterations=3,
        ),
        summarize_step,
    ],
    db=db,
)

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Send the example input to OpenAI."
    )
    args = parser.parse_args()
    version = workflow.save(db=db)
    if version is None:
        raise RuntimeError("Could not save the workflow.")
    loaded_workflow = get_workflow_by_id(
        db=db, id=workflow.id, version=version, registry=registry, strict=True
    )
    if loaded_workflow is None:
        raise RuntimeError("Could not reload the workflow.")
    print(f"Loaded {loaded_workflow.name} version {version}")
    for step in loaded_workflow.steps:
        print(f"  {step.name} ({type(step).__name__})")
    loaded_workflow.steps[0].end_condition([StepOutput(content="Short draft")])
    if args.run:
        loaded_workflow.print_response(
            input="Latest developments in AI agents", stream=True
        )
