"""Measure a product lookup without a database or model."""

from agno.eval import SearchCase, SearchEval
from agno.eval.metrics import (
    MRR,
    ErrorRate,
    HitRate,
    Latency,
    Metric,
    Precision,
    Recall,
)


def search_products(query: str):
    return (
        [{"sku": "A1"}, {"sku": "A1"}, {"sku": "B2"}]
        if "lamp" in query
        else [{"sku": "C1"}]
    )


class ReturnedResults(Metric):
    """Fraction of queries that returned anything."""

    def score(self, row):
        return float(bool(row.ranked))


products = SearchEval(
    id="products",
    search=search_products,
    match_on="sku",
    cases=[
        SearchCase("oak desk", "C1", category="furniture"),
        SearchCase("desk lamp", ["B2", "B3"], category="lighting"),
    ],
    metrics=[
        HitRate(2, min_score=1),
        Recall(2),
        Precision(2),
        MRR(2),
        Latency(95),
        ErrorRate(0),
        ReturnedResults(),
    ],
)

if __name__ == "__main__":
    print(products.run().to_dict())
    print(products.run(category="lighting").to_dict())
