"""Compare the first result with the top two on a pair of offline searches."""

from agno.eval import SearchCase, SearchEval, cli
from agno.eval.metrics import MRR, ErrorRate, HitRate, Latency


def search(query: str) -> list[dict[str, str]]:
    if "runs" in query:
        return [{"path": "/sessions"}, {"path": "/history"}]
    return [{"path": "/tools"}]


evaluation = SearchEval(
    id="guide-search",
    search=search,
    match_on="path",
    cases=[
        SearchCase(
            "How do I limit past runs?", "/history", name="history", tags=("howto",)
        ),
        SearchCase("Where can I find tools?", "/tools", name="tools", tags=("lookup",)),
    ],
    metrics=[
        HitRate(k=1),
        HitRate(k=2, min_score=1),
        MRR(k=2),
        Latency(),
        ErrorRate(max_rate=0),
    ],
)

if __name__ == "__main__":
    raise SystemExit(cli(evaluation))
