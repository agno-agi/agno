"""Run offline with python history.py. Set FULL_PAGE=1 to expand the guide."""

from os import getenv

from agno.agent import Agent
from agno.eval import Case, EvalSuite, RetrievalExpectation, SearchCase, SearchEval, cli
from agno.eval.metrics import (
    MRR,
    CompletionTime,
    Cost,
    FirstText,
    HitRate,
    TermCoverage,
    ToolCalls,
)
from agno.knowledge.page import PageContext, PageEvidence, SearchResultFormat
from agno.scorer import CitationScorer, GroundednessScorer, OutputScorer

if __package__:
    from ._history_fixture import ExampleModel, Guide, read_history
else:
    from _history_fixture import ExampleModel, Guide, read_history

guide = Guide()
formatting = SearchResultFormat()


async def search_guide(query: str):
    return formatting.format(await guide.asearch_pages(query))


assistant = Agent(
    id="history",
    model=ExampleModel("reader"),
    telemetry=False,
    context=PageContext(
        knowledge=guide,
        search_result_format=formatting,
        include_previous_query=False,
        expand_pages=getenv("FULL_PAGE") == "1",
        max_page_chars=24000,
        expansion_timeout=None,
        renderer=PageEvidence.render,
    ),
    tools=[read_history],
    instructions="""Use the history guide to answer the question.
    Read the full guide when the excerpt lacks the setting. Cite the source.""",
)

questions = [
    Case(
        name="recent-turns",
        input="How do I send just the last three runs to the model?",
        criteria="Enable history and set num_history_runs to three.",
        retrieval=RetrievalExpectation(
            sources=["/history"],
            expected_terms=["add_history_to_context", "num_history_runs"],
        ),
        tags=["memory", "howto"],
    ),
    Case(
        name="enable-history",
        input="What enables history and how can I limit it to three runs?",
        criteria="Explain the history setting and the three-run limit.",
        retrieval=RetrievalExpectation(
            sources=["/history"], expected_terms=["add_history_to_context"]
        ),
        tags=["memory"],
    ),
]

search = SearchEval(
    id="history-search",
    search=search_guide,
    match_on="path",
    cases=SearchCase.from_cases(questions),
    metrics=[HitRate(k=1), MRR(k=10)],
)
answers = EvalSuite(
    id="history-answers",
    agent=assistant,
    cases=questions,
    scorers=[
        OutputScorer(max_tool_calls=1),
        GroundednessScorer(
            model=ExampleModel("judge"),
            knowledge=guide,
            citations=CitationScorer(base_url="https://example.org"),
            required_terms=["add_history_to_context", "num_history_runs"],
        ),
    ],
    metrics=[
        HitRate(k=1),
        TermCoverage(),
        FirstText(percentile=50),
        FirstText(percentile=95),
        CompletionTime(percentile=95),
        ToolCalls(),
        Cost(),
    ],
    short_circuit=True,
)

if __name__ == "__main__":
    raise SystemExit(cli([search, answers], default_suites=[answers.id]))
