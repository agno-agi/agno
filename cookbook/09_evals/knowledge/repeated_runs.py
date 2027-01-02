"""Run offline with python repeated_runs.py --repeat 3.

The second answer omits a setting and the guide moves to second place.
Use STABLE=1 to run the corrected version.
"""

from itertools import cycle
from os import getenv

from _history_fixture import EXCERPT, PAGE, ExampleModel
from agno.agent import Agent
from agno.eval import Case, EvalSuite, SearchCase, SearchEval, cli
from agno.eval.metrics import MRR, HitRate
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.scorer import OutputScorer

stable = getenv("STABLE") == "1"


class HistoryModel(ExampleModel):
    def __init__(self):
        super().__init__("history")
        self.answers = cycle([PAGE] if stable else [PAGE, EXCERPT, PAGE])

    def invoke(self, messages, **kwargs):
        return ModelResponse(
            role="assistant",
            content=next(self.answers),
            response_usage=MessageMetrics(
                input_tokens=30, output_tokens=12, total_tokens=42, cost=0.002
            ),
        )


question = "How do I include the last three runs in the model context?"
answers = EvalSuite(
    id="history-answers",
    agent=Agent(model=HistoryModel(), telemetry=False),
    cases=[Case("recent-turns", question, tags=["history"])],
    scorers=[OutputScorer(required=["num_history_runs=3"])],
)

positions = cycle([1] if stable else [1, 2, 1])


def search_guides(query: str):
    guides = [{"id": "history"}, {"id": "memory"}]
    return guides if next(positions) == 1 else guides[::-1]


search = SearchEval(
    id="history-search",
    cases=[SearchCase(question, "history", name="recent-turns", tags=["history"])],
    search=search_guides,
    metrics=[HitRate(k=1, min_score=0.6), MRR(k=2)],
)

if __name__ == "__main__":
    raise SystemExit(cli([answers, search]))
