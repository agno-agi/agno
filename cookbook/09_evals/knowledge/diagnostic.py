"""Run a full search diagnostic and inspect the report offline."""

from agno.eval import SearchCase, SearchEval, run_evals
from agno.eval.metrics import HitRate


def search(query: str):
    return [{"id": "returns"}] if query == "How do I return a lamp?" else []


products = SearchEval(
    id="products",
    search=search,
    cases=[
        SearchCase("How do I return a lamp?", ["returns"]),
        SearchCase("Where is my refund?", ["refunds"]),
    ],
    metrics=[HitRate(k=1, min_score=0.9)],
)

if __name__ == "__main__":
    report = run_evals([products], gate=False)
    result = report.to_dict()["evaluations"]["products"]
    print(result["status"], result["would_pass"], result["measurements"])
    print(result["timestamp"], result["duration_seconds"], result["configuration"])
    raise SystemExit(report.exit_code)
