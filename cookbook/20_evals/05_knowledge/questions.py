"""Check a search tool against the same source labels as an answer suite."""

from agno.eval import Case, RetrievalExpectation, SearchCase, SearchEval, cli
from agno.eval.metrics import MRR, HitRate
from agno.tools import tool

pages = {
    "/teams": "A team has a leader and members.",
    "/tools/tool-call-limit": "The tool call limit (tool_call_limit) applies to the leader. Members have their own limits.",
}


@tool
def search_docs(query: str) -> list[dict[str, str]]:
    """Rank local pages by the words they share with the question."""
    words = set(query.lower().split())
    ranked = sorted(
        pages,
        key=lambda path: len(words.intersection(pages[path].lower().split())),
        reverse=True,
    )
    return [{"path": path, "text": pages[path]} for path in ranked]


def page_available(path: str) -> bool | None:
    """Distinguish an empty page from a missing path."""
    if path in pages:
        return bool(pages[path].strip())
    return None


questions = [
    Case(
        name="team-limit",
        input="Does a team's tool call limit also limit each member?",
        criteria="Explain that the limit applies to the leader and members can have their own limits.",
        retrieval=RetrievalExpectation(
            sources=["/tools/tool-call-limit"],
            expected_terms=["tool_call_limit"],
        ),
        tags=("tools", "howto"),
    )
]

evaluation = SearchEval(
    id="docs-search",
    search=search_docs,
    corpus=page_available,
    match_on="path",
    cases=SearchCase.from_cases(questions),
    metrics=[HitRate(k=1, min_score=1), MRR(k=10)],
)

if __name__ == "__main__":
    raise SystemExit(cli(evaluation))
