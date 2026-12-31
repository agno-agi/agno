"""Reload a router with its selector and research tools, then optionally run it with --run."""

import re
from argparse import ArgumentParser
from typing import List

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Router, Step, StepInput, Workflow, get_workflow_by_id

db = SqliteDb(db_file="tmp/save_router_steps.db", id="save_router_steps-db")

hackernews_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="HackerNews Agent",
    instructions="Research tech news and trends from Hacker News",
    tools=[HackerNewsTools()],
)

web_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="Web Agent",
    instructions="Research general information from the web",
    tools=[WebSearchTools()],
)

summary_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="Summary Agent",
    instructions="Summarize the research findings into a concise report",
)

hackernews_step = Step(
    name="HackerNewsStep",
    description="Research using HackerNews for tech topics",
    agent=hackernews_agent,
)

web_step = Step(
    name="WebStep",
    description="Research using web search for general topics",
    agent=web_agent,
)

summary_step = Step(
    name="SummaryStep",
    description="Summarize the research",
    agent=summary_agent,
)


# Selector function (will be serialized by name and restored via registry)
def select_research_step(step_input: StepInput) -> List[Step]:
    """Dynamically select which research step(s) to execute based on the input."""
    topic = step_input.input or step_input.previous_step_content or ""
    topic_lower = topic.lower()
    tech_keywords = [
        "ai",
        "machine learning",
        "programming",
        "software",
        "tech",
        "startup",
        "coding",
    ]

    selected_steps = []

    if any(
        re.search(rf"\b{keyword}\b", topic, re.IGNORECASE) for keyword in tech_keywords
    ):
        print("Router: Selected HackerNews step for tech topic")
        selected_steps.append(hackernews_step)

    if not selected_steps or "news" in topic_lower or "general" in topic_lower:
        print("Router: Selected Web step")
        selected_steps.append(web_step)

    return selected_steps


registry = Registry(
    tools=[HackerNewsTools(), WebSearchTools()],
    name="Router Workflow Registry",
    functions=[select_research_step],
)

workflow = Workflow(
    name="Router Research Workflow",
    description="Dynamically route to appropriate research steps based on topic",
    steps=[
        Router(
            name="ResearchRouter",
            description="Route to appropriate research agent based on topic",
            selector=select_research_step,
            choices=[hackernews_step, web_step],
        ),
        summary_step,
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
    router = loaded_workflow.steps[0]
    for choice in router.choices:
        print(choice.name, [tool.name for tool in choice.agent.tools])
    router.selector(StepInput(input="AI news"))
    if args.run:
        loaded_workflow.print_response(
            input="Latest developments in AI agents", stream=True
        )
