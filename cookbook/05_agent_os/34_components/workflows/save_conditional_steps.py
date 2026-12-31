"""Save a conditional workflow and restore its evaluator and research tools."""

import re
from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Condition, Step, StepInput, Workflow, get_workflow_by_id

db = SqliteDb(db_file="tmp/save_conditional_steps.db", id="save_conditional_steps-db")

hackernews_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="HackerNews Researcher",
    instructions="Research tech news and trends from Hacker News",
    tools=[HackerNewsTools()],
)

web_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="Web Researcher",
    instructions="Research general information from the web",
    tools=[WebSearchTools()],
)

content_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="Content Creator",
    instructions="Create well-structured content from research data",
)


# Evaluator function (will be serialized by name and restored via registry)
def is_tech_topic(step_input: StepInput) -> bool:
    """Returns True to execute the conditional steps, False to skip."""
    topic = step_input.input or step_input.previous_step_content or ""
    tech_keywords = [
        "ai",
        "machine learning",
        "programming",
        "software",
        "tech",
        "startup",
        "coding",
    ]
    is_tech = any(
        re.search(rf"\b{keyword}\b", topic, re.IGNORECASE) for keyword in tech_keywords
    )
    print(f"Condition: Topic is {'tech' if is_tech else 'not tech'}")
    return is_tech


registry = Registry(
    tools=[HackerNewsTools(), WebSearchTools()],
    name="Condition Workflow Registry",
    functions=[is_tech_topic],
)

research_hackernews_step = Step(
    name="ResearchHackerNews",
    description="Research tech news from Hacker News",
    agent=hackernews_agent,
)

research_web_step = Step(
    name="ResearchWeb",
    description="Research general information from web",
    agent=web_agent,
)

write_step = Step(
    name="WriteContent",
    description="Write the final content based on research",
    agent=content_agent,
)

workflow = Workflow(
    name="Conditional Research Workflow",
    description="Conditionally research from HackerNews for tech topics",
    steps=[
        Condition(
            name="TechTopicCondition",
            description="Check if topic is tech-related for HackerNews research",
            evaluator=is_tech_topic,
            steps=[research_hackernews_step],
        ),
        research_web_step,
        write_step,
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
    loaded_workflow.steps[0].evaluator(StepInput(input="AI news"))
    if args.run:
        loaded_workflow.print_response(
            input="AI tools for improving search quality", stream=True
        )
