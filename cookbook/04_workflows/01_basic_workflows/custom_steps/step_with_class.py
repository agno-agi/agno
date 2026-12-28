"""Configure a callable executor to limit how many items appear in a newsletter."""

import asyncio
from argparse import ArgumentParser
from dataclasses import dataclass

from agno.workflow import Step, StepInput, StepOutput, Workflow


def select_articles(step_input: StepInput) -> StepOutput:
    articles = [
        "Python lists for beginners",
        "Working with Python dictionaries",
        "Getting started with SQL",
        "Python file handling",
    ]
    topic = str(step_input.input).casefold()
    return StepOutput(
        content="\n".join(title for title in articles if topic in title.casefold())
    )


@dataclass
class Newsletter:
    limit: int

    def __call__(self, step_input: StepInput) -> StepOutput:
        articles = str(step_input.previous_step_content).splitlines()
        selected = articles[: self.limit]
        return StepOutput(
            content="\n".join(f"- {title}" for title in selected)
            or "No matching articles."
        )


@dataclass
class AsyncNewsletter:
    formatter: Newsletter

    async def __call__(self, step_input: StepInput) -> StepOutput:
        return self.formatter(step_input)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--async", dest="use_async", action="store_true")
    options = parser.parse_args()
    formatter = Newsletter(options.limit)
    executor = AsyncNewsletter(formatter) if options.use_async else formatter
    workflow = Workflow(
        name="Newsletter",
        steps=[select_articles, Step(name="Choose articles", executor=executor)],
    )
    if options.use_async:
        result = asyncio.run(workflow.arun("Python"))
    else:
        result = workflow.run("Python")
    result.raise_for_status()
    print(result.content)
