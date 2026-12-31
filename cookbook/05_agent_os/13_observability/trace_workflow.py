"""Compare a news briefing with and without a conditional review."""

from argparse import ArgumentParser
from contextlib import closing

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.hackernews import HackerNewsTools
from agno.tracing import setup_tracing
from agno.workflow.condition import Condition
from agno.workflow.step import Step
from agno.workflow.types import StepInput
from agno.workflow.workflow import Workflow
from fastapi import FastAPI


def needs_review(step_input: StepInput) -> bool:
    return isinstance(step_input.input, str) and step_input.input.lower().startswith(
        "verify:"
    )


def build_workflow(db: SqliteDb) -> Workflow:
    reporter = Agent(
        id="reporter",
        name="Reporter",
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools(enable_get_user_details=False)],
        instructions="""\
Fetch the top three Hacker News stories.
Return their titles and links in the original order.
""",
    )
    summarizer = Agent(
        name="Summarizer",
        model="openai:gpt-6.1-terra",
        instructions="Turn the headlines into a short linked briefing.",
    )
    reviewer = Agent(
        name="Reviewer",
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools(enable_get_user_details=False)],
        instructions="""\
Fetch the top three stories again and compare them with the briefing.
Return the briefing and flag any changes in the rankings.
""",
    )
    writer = Agent(
        name="Writer",
        model="openai:gpt-6.1-terra",
        instructions="Write the final briefing with links and any review notes.",
    )
    return Workflow(
        id="news-brief",
        name="News Brief",
        db=db,
        steps=[
            Step(name="research", agent=reporter),
            Step(name="summarize", agent=summarizer),
            Condition(
                name="review_requested",
                evaluator=needs_review,
                steps=[Step(name="review", agent=reviewer)],
            ),
            Step(name="write_brief", agent=writer),
        ],
    )


def trace_store() -> SqliteDb:
    return SqliteDb(id="news-workflow-db", db_file="tmp/news_workflow.db")


def app() -> FastAPI:
    db = trace_store()
    return AgentOS(workflows=[build_workflow(db)], db=db, tracing=True).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run",
        action="store_true",
        help="Print one trace instead of starting AgentOS.",
    )
    parser.add_argument(
        "--skip-review", action="store_true", help="Omit the review in a direct run."
    )
    args = parser.parse_args()
    if args.skip_review and not args.run:
        parser.error("--skip-review requires --run")
    if args.run:
        with closing(trace_store()) as db:
            setup_tracing(db=db)
            workflow = build_workflow(db)
            result = workflow.run(
                "Summarize the top three Hacker News stories."
                if args.skip_review
                else "Verify: Summarize the top three Hacker News stories."
            )
            result.raise_for_status()
            print(result.content)

            _, total = db.get_traces(workflow_id=workflow.id, limit=1)
            print("Stored workflow traces", total)
            trace = db.get_trace(run_id=result.run_id)
            if trace is None:
                raise RuntimeError("No trace found for this run.")
            print("Trace", trace.trace_id, trace.status)
            spans = db.get_spans(trace_id=trace.trace_id)
            for span in sorted(spans, key=lambda span: span.start_time):
                print(span.name, span.duration_ms, "ms")
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
