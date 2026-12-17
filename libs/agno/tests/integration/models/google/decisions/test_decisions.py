import os

import pytest

from typing import Literal

from pydantic import BaseModel, Field

from agno.models.decision import Choice, Noul, Score
from agno.models.google.decisions import GeminiDecisions

pytestmark = pytest.mark.skipif(not os.getenv("GOOGLE_API_KEY"), reason="GOOGLE_API_KEY not set")

QUESTIONS = {
    "urgent": Noul(instructions="Does the customer need this resolved today?"),
    "area": Choice(instructions="Which team owns this ticket?", options=["billing", "technical", "sales"]),
    "severity": Score(instructions="How badly is the product affected?", levels=["Cosmetic", "Degraded", "Outage"]),
}

TICKET = "Checkout has returned 500 errors for an hour and our sale launches tomorrow morning."


def _check(result):
    assert set(result) == set(QUESTIONS)
    assert 0 <= result["urgent"].probability <= 1
    assert result["area"].value in {"billing", "technical", "sales"}
    assert abs(sum(result["area"].probabilities.values()) - 1) < 0.05
    assert result["severity"].label in {"Cosmetic", "Degraded", "Outage"}
    assert result.metrics is not None and result.metrics.input_tokens > 0


def test_decide():
    _check(GeminiDecisions().decide(state=TICKET, questions=QUESTIONS))


async def test_adecide():
    _check(await GeminiDecisions().adecide(state=TICKET, questions=QUESTIONS))


class Ticket(BaseModel):
    """Triage a support ticket."""

    urgent: bool = Field(description="Does the customer need this resolved today?")
    area: Literal["billing", "technical", "sales"] = Field(description="Which team owns this ticket?")


async def test_adecide_with_schema():
    result = await GeminiDecisions().adecide(TICKET, Ticket)
    assert isinstance(result.output, Ticket)
    assert result.output.area == result["area"].value
