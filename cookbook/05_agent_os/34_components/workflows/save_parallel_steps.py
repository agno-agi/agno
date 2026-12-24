"""Save parallel research steps and restore their tools with a registry."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Parallel, Step, Workflow, get_workflow_by_id

db = SqliteDb(db_file="tmp/save_parallel_steps.db", id="save_parallel_steps-db")

hackernews_researcher = Agent(
    model="openai:gpt-6.1-terra",
    name="HackerNews Researcher",
    instructions="Research tech news and trends from Hacker News",
    tools=[HackerNewsTools()],
)

web_researcher = Agent(
    model="openai:gpt-6.1-terra",
    name="Web Researcher",
    instructions="Research general information from the web",
    tools=[WebSearchTools()],
)

writer = Agent(
    model="openai:gpt-6.1-terra",
    name="Content Writer",
    instructions="Write well-structured content from research findings",
)

reviewer = Agent(
    model="openai:gpt-6.1-terra",
    name="Content Reviewer",
    instructions="Review and improve the written content",
)

research_hn_step = Step(
    name="ResearchHackerNews",
    description="Research tech news from Hacker News",
    agent=hackernews_researcher,
)

research_web_step = Step(
    name="ResearchWeb",
    description="Research information from the web",
    agent=web_researcher,
)

write_step = Step(
    name="WriteArticle",
    description="Write article from research findings",
    agent=writer,
)

review_step = Step(
    name="ReviewArticle",
    description="Review and finalize the article",
    agent=reviewer,
)

registry = Registry(tools=[HackerNewsTools(), WebSearchTools()])

workflow = Workflow(
    name="Parallel Research Pipeline",
    description="Research from multiple sources in parallel, then write and review",
    steps=[
        Parallel(
            research_hn_step,
            research_web_step,
            name="ParallelResearch",
            description="Run HackerNews and Web research in parallel",
        ),
        write_step,
        review_step,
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
    for branch in loaded_workflow.steps[0].steps:
        print(branch.name, [tool.name for tool in branch.agent.tools])
    if args.run:
        loaded_workflow.print_response(
            input="Latest developments in AI agents", stream=True
        )
