"""Override one dependency and keep the workflow’s default audience."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--preview", action="store_true", help="Override the release and add a feature."
    )
    args = parser.parse_args()
    writer = Agent(
        name="Release writer",
        model="openai:gpt-6.1-terra",
        instructions="""\
Write a one-sentence release note naming the supplied audience and release.
Mention a feature only if one appears in the settings.
""",
    )
    workflow = Workflow(
        name="Release note",
        steps=[Step(name="Write", agent=writer, max_retries=0)],
        dependencies={"audience": "librarians", "release": "v2"},
        add_dependencies_to_context=True,
    )
    changes = {"release": "v3", "feature": "barcode lookup"} if args.preview else None
    result = workflow.run("Introduce our catalog update.", dependencies=changes)
    result.raise_for_status()
    print(result.content)
