"""Store a run in SQLite and follow its agent, model and tool spans."""


def run_trace_demo() -> None:
    from collections import defaultdict

    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.tools.hackernews import HackerNewsTools
    from agno.tracing import setup_tracing
    from agno.tracing.schemas import Span

    # The default processor saves each span as it finishes.
    db = SqliteDb(db_file="tmp/traces.db")
    setup_tracing(db=db)

    agent = Agent(
        name="HackerNews Agent",
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools()],
        instructions="""\
Use Hacker News to find recent stories.
Give a short summary and include a link to each story.
""",
    )
    response = agent.run("What is the latest news on AI?")
    response.raise_for_status()
    print(response.content)

    # The database may contain older traces. Select only this run.
    trace = db.get_trace(run_id=response.run_id)
    if trace is None:
        raise RuntimeError(
            "No trace for this run. Run the example in a fresh Python process."
        )

    spans = db.get_spans(trace_id=trace.trace_id)
    if not spans:
        raise RuntimeError(f"No spans found for trace {trace.trace_id}.")

    print(f"Trace ID: {trace.trace_id}")
    print(
        f"{trace.status} in {trace.duration_ms:.1f}ms, {len(spans)} spans, {trace.error_count} errors"
    )

    # Follow parent IDs to distinguish direct calls from nested calls.
    children = defaultdict(list)
    span_ids = {span.span_id for span in spans}
    for span in sorted(spans, key=lambda item: item.start_time):
        parent = span.parent_span_id
        children[parent if parent in span_ids else None].append(span)

    def print_span(span: Span, indent: str = "") -> None:
        attributes = span.attributes
        kind = attributes.get("openinference.span.kind", span.span_kind)
        print(
            f"{indent}{kind} {span.name} ({span.duration_ms:.1f}ms, {span.status_code})"
        )

        # Avoid echoing raw prompts and tool arguments from stored spans.
        for key in (
            "tool.name",
            "llm.model_name",
            "llm.token_count.prompt",
            "llm.token_count.completion",
        ):
            if key in attributes:
                print(f"{indent}  {key}: {attributes[key]}")

        for child in children.get(span.span_id, []):
            print_span(child, indent + "  ")

    for root in children[None]:
        print_span(root)


if __name__ == "__main__":
    run_trace_demo()
