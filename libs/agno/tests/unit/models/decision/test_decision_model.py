import json
import os
from copy import deepcopy
from typing import Any, Callable, Dict, List, Literal, Optional
from unittest.mock import patch

import httpx
import pytest
from pydantic import BaseModel, Field, ValidationError, field_validator
from typing_extensions import Annotated

from agno.exceptions import (
    DecisionOutputError,
    DecisionRefusedError,
    ModelAuthenticationError,
    ModelProviderError,
    ModelRateLimitError,
)
from agno.models.decision import (
    BinaryAnswer,
    Choice,
    ChoiceAnswer,
    DecisionModel,
    DecisionResult,
    Noul,
    Predicate,
    RefusalAnswer,
    Score,
    ScoreAnswer,
)
from agno.models.perplexity import PerplexityDecisions
from agno.models.typesafe import Jev
from agno.utils.http import get_default_async_client, get_default_sync_client

TRIAGE_QUESTIONS = {
    "urgent": Noul(instructions="Customer is losing money", yes="Money or a deadline today", no="Can wait"),
    "area": Choice(instructions="Which team owns this", options={"billing": "Payments", "technical": None}),
    "severity": Score(instructions="How bad", levels={"Cosmetic": "Looks only", "Degraded": None, "Outage": "Down"}),
}

TRIAGE_RESPONSE = {
    "model": "jev-1.13.0",
    "answers": {
        "urgent": {"type": "noul", "noul": 0.93},
        "area": {
            "type": "choice",
            "choice": "technical",
            "probabilities": {"billing": 0.1, "technical": 0.9},
            "confidence": 0.8,
        },
        "severity": {
            "type": "score",
            "score": 1.43,
            "legend": {"0": "Cosmetic: Looks only", "1": "Degraded", "2": "Outage: Down"},
            "probabilities": {"0": 0.0, "1": 0.57, "2": 0.43},
            "confidence": 0.35,
        },
    },
    "usage": {"input_tokens": 210, "output_tokens": 31},
}


class Recorder:
    def __init__(self, responses: List[httpx.Response]):
        self.responses = responses
        self.requests: List[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses[min(len(self.requests), len(self.responses)) - 1]

    @property
    def body(self) -> Dict[str, Any]:
        return json.loads(self.requests[-1].content)


def make_model(
    responses: List[httpx.Response], async_client: bool = False, factory: Callable[..., DecisionModel] = Jev, **kwargs
):
    recorder = Recorder(responses)
    transport = httpx.MockTransport(recorder)
    client = httpx.AsyncClient(transport=transport) if async_client else httpx.Client(transport=transport)
    model = factory(api_key="test-key", http_client=client, **kwargs)
    return model, recorder


def ok(body: Dict[str, Any] = TRIAGE_RESPONSE) -> httpx.Response:
    return httpx.Response(200, json=body)


# ---------------------------------------------------------------------------
# Request encoding
# ---------------------------------------------------------------------------


def test_request_encodes_each_question_type():
    model, recorder = make_model([ok()])
    model.decide("Checkout is down", TRIAGE_QUESTIONS)

    request = recorder.requests[0]
    assert str(request.url) == "https://api.typesafe.ai/v1/systemone"
    assert request.headers["Authorization"] == "Bearer test-key"
    assert recorder.body == {
        "model": "jev-latest",
        "state": "Checkout is down",
        "questions": {
            "urgent": {
                "type": "noul",
                "instructions": "Customer is losing money",
                "criteria": {"true": "Money or a deadline today", "false": "Can wait"},
            },
            "area": {
                "type": "choice",
                "instructions": "Which team owns this",
                "criteria": {"billing": "Payments", "technical": None},
            },
            "severity": {
                "type": "score",
                "instructions": "How bad",
                "criteria": ["Cosmetic: Looks only", "Degraded", "Outage: Down"],
            },
        },
    }


def test_request_params_are_sent_but_cannot_replace_the_question_fields():
    model, recorder = make_model(
        [ok()], factory=PerplexityDecisions, request_params={"mode": "web_grounding", "model": "other", "state": "x"}
    )
    model.decide("ticket text", TRIAGE_QUESTIONS)
    assert recorder.body["mode"] == "web_grounding"
    assert (recorder.body["model"], recorder.body["state"]) == ("pplx-decider-latest", "ticket text")


@pytest.mark.asyncio
async def test_request_params_are_sent_on_adecide():
    model, recorder = make_model([ok()], async_client=True, request_params={"mode": "web_grounding"})
    await model.adecide("ticket text", TRIAGE_QUESTIONS)
    assert recorder.body["mode"] == "web_grounding"


def test_noul_without_criteria_omits_criteria():
    model, recorder = make_model([ok({"answers": {"q": {"type": "noul", "noul": 0.2}}})])
    model.decide({"ticket": "hi"}, {"q": Noul(instructions="Is it spam")})
    assert recorder.body["state"] == {"ticket": "hi"}
    assert recorder.body["questions"]["q"] == {"type": "noul", "instructions": "Is it spam"}


def test_choice_options_accept_a_list():
    choice = Choice(instructions="Pick", options=["a", "b"])
    assert choice.options == {"a": None, "b": None}


def test_questions_accept_plain_dicts():
    model, recorder = make_model([ok({"answers": {"q": {"type": "noul", "noul": 0.7}}})])
    result = model.decide("x", {"q": {"type": "noul", "instructions": "Is it spam"}})
    assert result["q"].value is True


# ---------------------------------------------------------------------------
# Response decoding
# ---------------------------------------------------------------------------


def test_response_decodes_each_answer_type():
    model, _ = make_model([ok()])
    result = model.decide("Checkout is down", TRIAGE_QUESTIONS)

    assert result["urgent"] == BinaryAnswer(probability=0.93, value=True)
    assert result["area"] == ChoiceAnswer(
        value="technical", probabilities={"billing": 0.1, "technical": 0.9}, confidence=0.8
    )
    assert result["severity"] == ScoreAnswer(
        value=1.43,
        level=1,
        label="Degraded",
        probabilities={"Cosmetic": 0.0, "Degraded": 0.57, "Outage": 0.43},
        confidence=0.35,
    )
    assert result.model == "jev-1.13.0"
    assert result.metrics is not None
    assert (result.metrics.input_tokens, result.metrics.output_tokens, result.metrics.total_tokens) == (210, 31, 241)
    assert result.metrics.duration is not None
    assert set(result) == {"urgent", "area", "severity"}


def test_noul_threshold_sets_value():
    response = ok({"answers": {"q": {"type": "noul", "noul": 0.7}}})
    model, _ = make_model([response, response])
    assert model.decide("x", {"q": Noul(instructions="i")})["q"].value is True
    assert model.decide("x", {"q": Noul(instructions="i", threshold=0.8)})["q"].value is False


def test_refusal_answer():
    model, _ = make_model([ok({"answers": {"q": {"type": "refusal"}}})])
    result = model.decide("x", {"q": Noul(instructions="i")}, allow_refusals=True)
    assert isinstance(result["q"], RefusalAnswer)


def test_missing_answer_raises():
    model, _ = make_model([ok({"answers": {}})])
    with pytest.raises(ModelProviderError, match="no answer for question 'q'"):
        model.decide("x", {"q": Noul(instructions="i")})


def test_malformed_answer_raises():
    model, _ = make_model([ok({"answers": {"q": {"type": "noul"}}})])
    with pytest.raises(ModelProviderError, match="does not match the question"):
        model.decide("x", {"q": Noul(instructions="i")})


# ---------------------------------------------------------------------------
# Errors and retries
# ---------------------------------------------------------------------------


def test_auth_error_is_not_retried():
    model, recorder = make_model([httpx.Response(401, json={"error": {"message": "bad key"}})], retries=2)
    with pytest.raises(ModelAuthenticationError, match="bad key"):
        model.decide("x", {"q": Noul(instructions="i")})
    assert len(recorder.requests) == 1


def test_server_error_is_retried():
    model, recorder = make_model(
        [httpx.Response(500, text="boom"), ok({"answers": {"q": {"type": "noul", "noul": 0.9}}})],
        retries=1,
        delay_between_retries=0,
    )
    assert model.decide("x", {"q": Noul(instructions="i")})["q"].probability == 0.9
    assert len(recorder.requests) == 2


def test_rate_limit_raises_rate_limit_error_after_retries():
    model, recorder = make_model([httpx.Response(429, json={"error": "slow down"})], retries=1, delay_between_retries=0)
    with pytest.raises(ModelRateLimitError, match="slow down"):
        model.decide("x", {"q": Noul(instructions="i")})
    assert len(recorder.requests) == 2


def test_bad_request_is_not_retried():
    model, recorder = make_model([httpx.Response(400, json={"error": "too many questions"})], retries=2)
    with pytest.raises(ModelProviderError, match="too many questions"):
        model.decide("x", {"q": Noul(instructions="i")})
    assert len(recorder.requests) == 1


def test_connection_error_is_a_provider_error():
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    model = Jev(api_key="k", http_client=httpx.Client(transport=httpx.MockTransport(fail)))
    with pytest.raises(ModelProviderError, match="refused"):
        model.decide("x", {"q": Noul(instructions="i")})


# ---------------------------------------------------------------------------
# Async
# ---------------------------------------------------------------------------


async def test_adecide_matches_decide():
    model, recorder = make_model([ok()], async_client=True)
    result = await model.adecide("Checkout is down", TRIAGE_QUESTIONS)
    assert result["severity"].label == "Degraded"
    assert recorder.body["questions"]["area"]["criteria"] == {"billing": "Payments", "technical": None}


async def test_adecide_retries():
    model, recorder = make_model(
        [httpx.Response(503), ok({"answers": {"q": {"type": "noul", "noul": 0.1}}})],
        async_client=True,
        retries=1,
        delay_between_retries=0,
    )
    assert (await model.adecide("x", {"q": Noul(instructions="i")}))["q"].value is False
    assert len(recorder.requests) == 2


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def test_provider_defaults():
    jev = Jev(api_key="k")
    assert (jev.id, jev.name, jev.provider, jev._url()) == (
        "jev-latest",
        "Jev",
        "TypeSafe",
        "https://api.typesafe.ai/v1/systemone",
    )
    perplexity = PerplexityDecisions(api_key="k")
    assert (perplexity.id, perplexity.provider, perplexity._url()) == (
        "pplx-decider-latest",
        "Perplexity",
        "https://api.perplexity.ai/v1/decisions",
    )
    assert jev.to_dict() == {"name": "Jev", "id": "jev-latest", "provider": "TypeSafe"}


def test_self_hosted_needs_no_key():
    model, recorder = make_model(
        [ok({"answers": {"q": {"type": "noul", "noul": 0.5}}})],
        factory=DecisionModel,
        id="pplx-decider-v1-27b",
        base_url="http://localhost:30000/",
    )
    model.api_key = None
    model.decide("x", {"q": Noul(instructions="i")})
    assert str(recorder.requests[0].url) == "http://localhost:30000/v1/systemone"
    assert "Authorization" not in recorder.requests[0].headers
    assert model.provider == "DecisionModel (pplx-decider-v1-27b)"


def test_missing_base_url_raises():
    with pytest.raises(ValueError, match="base_url"):
        DecisionModel(id="m").decide("x", {"q": Noul(instructions="i")})


def test_api_key_from_env():
    with patch.dict(os.environ, {"TYPESAFE_API_KEY": "env-key"}):
        assert Jev()._headers()["Authorization"] == "Bearer env-key"


def test_missing_api_key_raises():
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ModelAuthenticationError, match="TYPESAFE_API_KEY"):
            Jev()._headers()


def test_shared_client_is_used_without_client_params():
    model = Jev(api_key="k")
    assert model.get_client() is get_default_sync_client()
    assert model.get_async_client() is get_default_async_client()
    assert model.client is None and model.async_client is None


def test_dedicated_client_is_cached_and_rebuilt_after_close():
    model = Jev(api_key="k", client_params={"timeout": 5})
    client = model.get_client()
    assert client is not get_default_sync_client()
    assert model.get_client() is client
    client.close()
    assert model.get_client() is not client


def test_deepcopy_drops_cached_clients():
    model = Jev(api_key="k", client_params={"timeout": 5})
    model.get_client()
    copied = deepcopy(model)
    assert copied.client is None
    assert copied.api_key == "k"


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "build",
    [
        lambda: Choice(instructions="i", options=["only"]),
        lambda: Choice(instructions="i", options=["a", "a"]),
        lambda: Score(instructions="i", levels=["one"]),
        lambda: Score(instructions="i", levels=[str(n) for n in range(11)]),
        lambda: Noul(instructions="i", threshold=1.0),
        lambda: Noul(instructions="i", yes="only yes"),
    ],
)
def test_invalid_questions_raise(build):
    with pytest.raises(ValidationError):
        build()


def test_decide_rejects_empty_questions_and_bad_state():
    model = Jev(api_key="k")
    with pytest.raises(ValueError, match="at least one question"):
        model.decide("x", {})
    with pytest.raises(TypeError, match="state must be"):
        model.decide(42, {"q": Noul(instructions="i")})  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Noul and Predicate
# ---------------------------------------------------------------------------


def test_predicate_is_sent_as_noul_and_answered_as_predicate():
    model, recorder = make_model([ok({"answers": {"q": {"type": "noul", "noul": 0.8}}})])
    result = model.decide("x", {"q": Predicate(instructions="Is it spam", yes="Unsolicited", no="Expected")})
    assert recorder.body["questions"]["q"] == {
        "type": "noul",
        "instructions": "Is it spam",
        "criteria": {"true": "Unsolicited", "false": "Expected"},
    }
    assert result["q"] == BinaryAnswer(probability=0.8, value=True)


def test_questions_accept_predicate_dicts():
    model, _ = make_model([ok({"answers": {"q": {"type": "noul", "noul": 0.3}}})])
    result = model.decide("x", {"q": {"type": "predicate", "instructions": "Is it spam"}})
    assert result["q"] == BinaryAnswer(probability=0.3, value=False)


def test_predicate_validation_matches_noul():
    with pytest.raises(ValidationError):
        Predicate(instructions="i", no="only no")


# ---------------------------------------------------------------------------
# Answers that do not match the question
# ---------------------------------------------------------------------------

CHOICE = Choice(instructions="Which team", options=["billing", "technical"])
SCORE = Score(instructions="How bad", levels=["Cosmetic", "Degraded", "Outage"])


@pytest.mark.parametrize(
    "question, answer, message",
    [
        (
            CHOICE,
            {"type": "choice", "choice": "marketing", "probabilities": {"billing": 0.5, "technical": 0.5}},
            "'marketing' is not one of the options",
        ),
        (
            CHOICE,
            {"type": "choice", "choice": "billing", "probabilities": {"billing": 1.0}},
            "probabilities are keyed by",
        ),
        (
            SCORE,
            {"type": "score", "score": 2.0, "probabilities": {"Cosmetic": 0.05, "Degraded": 0.1, "Outage": 0.85}},
            "does not match the question",
        ),
        (
            SCORE,
            {"type": "score", "score": 1.0, "probabilities": {"0": 0.5, "1": 0.5}},
            "expected level indices 0-2",
        ),
        (
            SCORE,
            {"type": "score", "score": 5.0, "probabilities": {"0": 0.1, "1": 0.1, "2": 0.8}},
            "outside the level range",
        ),
    ],
)
def test_answer_that_does_not_match_the_question_raises(question, answer, message):
    model, _ = make_model([ok({"answers": {"q": answer}})])
    with pytest.raises(ModelProviderError, match=message):
        model.decide("x", {"q": question})


def test_noul_confidence_is_kept_when_reported():
    model, _ = make_model([ok({"answers": {"q": {"type": "noul", "noul": 0.03, "confidence": 0.97}}})])
    assert model.decide("x", {"q": Noul(instructions="i")})["q"] == BinaryAnswer(
        probability=0.03, value=False, confidence=0.97
    )


# ---------------------------------------------------------------------------
# Malformed responses and inputs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        [1, 2],
        "text",
        None,
        {"answers": [{"urgent": 1}]},
        {"answers": {"urgent": 0.9}},
    ],
)
def test_response_of_the_wrong_shape_is_a_provider_error(body):
    model, _ = make_model([httpx.Response(200, json=body)])
    with pytest.raises(ModelProviderError):
        model.decide("x", {"urgent": Noul(instructions="q")})


def test_usage_with_bad_token_counts_is_ignored():
    body = {"answers": {"urgent": {"type": "noul", "noul": 0.9}}, "usage": {"input_tokens": "many"}}
    model, _ = make_model([httpx.Response(200, json=body)])
    result = model.decide("x", {"urgent": Noul(instructions="q")})
    assert result.metrics is not None and result.metrics.input_tokens == 0


@pytest.mark.parametrize("probability", [1.7, -0.2, float("nan")])
def test_binary_probability_outside_zero_to_one_raises(probability):
    with pytest.raises(ValueError, match="not between 0 and 1"):
        Noul(instructions="q").answer(probability)
    with pytest.raises(ValueError, match="not between 0 and 1"):
        Predicate(instructions="q").answer(probability)


def test_choice_and_score_probabilities_outside_zero_to_one_raise():
    choice = {"type": "choice", "choice": "a", "probabilities": {"a": 2.5, "b": -1.5}}
    model, _ = make_model([ok({"answers": {"q": choice}})])
    with pytest.raises(ModelProviderError, match="not between 0 and 1"):
        model.decide("x", {"q": Choice(instructions="q", options=["a", "b"])})

    score = {"type": "score", "score": 0.5, "probabilities": {"0": 1.5, "1": -0.5}}
    model, _ = make_model([ok({"answers": {"q": score}})])
    with pytest.raises(ModelProviderError, match="not between 0 and 1"):
        model.decide("x", {"q": Score(instructions="q", levels=["low", "high"])})


def test_list_state_with_items_that_are_not_str_raises():
    model, recorder = make_model([ok()])
    with pytest.raises(TypeError, match="list of str"):
        model.decide(["a", 1], TRIAGE_QUESTIONS)  # type: ignore[list-item]
    assert recorder.requests == []


def test_error_body_nested_under_detail_is_unwrapped():
    detail = {"detail": {"error_type": "authentication_error", "message": "Cannot authenticate with the server."}}
    model, _ = make_model([httpx.Response(401, json=detail)])
    with pytest.raises(ModelAuthenticationError) as raised:
        model.decide("x", TRIAGE_QUESTIONS)
    assert raised.value.message == "Cannot authenticate with the server."


@pytest.mark.asyncio
async def test_http_client_of_the_wrong_kind_raises():
    model, recorder = make_model([ok()])
    with pytest.raises(TypeError, match="needs an httpx.AsyncClient"):
        await model.adecide("x", TRIAGE_QUESTIONS)
    model, recorder = make_model([ok()], async_client=True)
    with pytest.raises(TypeError, match="needs an httpx.Client"):
        model.decide("x", TRIAGE_QUESTIONS)
    assert recorder.requests == []


def test_model_falls_back_to_the_requested_id():
    body = {"answers": {"urgent": {"type": "noul", "noul": 0.9}}}
    model, _ = make_model([ok(body)])
    assert model.decide("x", {"urgent": Noul(instructions="q")}).model == "jev-latest"


def test_questions_are_hashable_so_optional_annotated_works():
    from typing import Optional

    from typing_extensions import Annotated

    score = Score(instructions="q", levels=["low", "high"])
    assert Optional[Annotated[int, score]] is not None
    assert hash(score) == hash(Score(instructions="q", levels=["low", "high"]))
    assert hash(Noul(instructions="q")) != hash(Predicate(instructions="q"))
    assert isinstance(hash(Choice(instructions="q", options=["a", "b"])), int)


# ---------------------------------------------------------------------------
# Review follow-ups
# ---------------------------------------------------------------------------


def test_response_that_does_not_parse_is_retried():
    good = {"answers": {"urgent": {"type": "noul", "noul": 0.9}}}
    model, recorder = make_model([ok({"answers": {}}), ok(good)], retries=2, delay_between_retries=0)
    result = model.decide("x", {"urgent": Noul(instructions="q")})
    assert result["urgent"].value is True
    assert len(recorder.requests) == 2


@pytest.mark.asyncio
async def test_async_response_that_does_not_parse_is_retried():
    model, recorder = make_model([ok({"answers": {}})], async_client=True, retries=2, delay_between_retries=0)
    with pytest.raises(ModelProviderError, match="no answer"):
        await model.adecide("x", {"urgent": Noul(instructions="q")})
    assert len(recorder.requests) == 3


def test_state_values_json_cannot_encode_are_sent_as_strings():
    from datetime import datetime

    model, recorder = make_model([ok()])
    model.decide({"at": datetime(2026, 1, 2, 3, 4, 5), "n": 1}, TRIAGE_QUESTIONS)
    assert recorder.body["state"] == {"at": "2026-01-02 03:04:05", "n": 1}


def test_choice_that_is_not_the_most_likely_option_raises():
    answer = {"type": "choice", "choice": "a", "probabilities": {"a": 0.01, "b": 0.99}}
    model, _ = make_model([ok({"answers": {"q": answer}})])
    with pytest.raises(ModelProviderError, match="not the most likely option"):
        model.decide("x", {"q": Choice(instructions="q", options=["a", "b"])})


def test_choice_in_a_rounded_tie_is_accepted():
    answer = {"type": "choice", "choice": "a", "probabilities": {"a": 0.5, "b": 0.5}}
    model, _ = make_model([ok({"answers": {"q": answer}})])
    assert model.decide("x", {"q": Choice(instructions="q", options=["a", "b"])})["q"].value == "a"


def test_score_is_not_checked_against_coarsely_rounded_probabilities():
    answer = {"type": "score", "score": 0.84, "probabilities": {"0": 0.4, "1": 0.3, "2": 0.3}}
    model, _ = make_model([ok({"answers": {"q": answer}})])
    assert model.decide("x", {"q": Score(instructions="q", levels=["a", "b", "c"])})["q"].value == 0.84


def test_answers_report_the_probability_of_the_chosen_value():
    model, _ = make_model([ok()])
    result = model.decide("x", TRIAGE_QUESTIONS)
    assert result["area"].probability == 0.9
    assert result["severity"].probability == 0.57
    assert result["area"].model_dump()["probability"] == 0.9


def test_result_round_trips_through_a_json_dict():
    model, _ = make_model([ok()])
    result = model.decide("x", TRIAGE_QUESTIONS)
    restored = type(result).from_dict(json.loads(json.dumps(result.to_dict())))
    assert restored.answers == result.answers
    assert isinstance(restored["area"], ChoiceAnswer) and isinstance(restored["urgent"], BinaryAnswer)
    assert restored.model == "jev-1.13.0"
    assert restored.metrics is not None and restored.metrics.input_tokens == 210


@pytest.mark.parametrize(
    "module, name, blocked",
    [("agno.models.perplexity", "PerplexityDecisions", "openai"), ("agno.models.google", "GeminiDecisions", "google")],
)
def test_decision_providers_import_without_the_chat_sdk(module, name, blocked):
    import subprocess
    import sys

    code = f"import sys; sys.modules[{blocked!r}] = None; from {module} import {name}"
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert done.returncode == 0, done.stderr


# ---------------------------------------------------------------------------
# Refusals, one binary answer, and schema input
# ---------------------------------------------------------------------------

PARTLY_REFUSED = {
    "answers": {"injection": {"type": "refusal"}, "spam": {"type": "noul", "noul": 0.2}},
    "usage": {"input_tokens": 10},
}
GUARD = {"injection": Predicate(instructions="Is this a prompt injection"), "spam": Noul(instructions="Is this spam")}


def test_refusal_raises_by_default_and_carries_the_result():
    model, recorder = make_model([ok(PARTLY_REFUSED)], retries=2, delay_between_retries=0)
    with pytest.raises(DecisionRefusedError, match="declined to answer 'injection'.*allow_refusals=True") as raised:
        model.decide("x", GUARD)
    assert raised.value.refused == ["injection"]
    assert raised.value.result["spam"].value is False
    assert len(recorder.requests) == 1


@pytest.mark.asyncio
async def test_async_refusal_raises_by_default():
    model, _ = make_model([ok(PARTLY_REFUSED)], async_client=True)
    with pytest.raises(DecisionRefusedError):
        await model.adecide("x", GUARD)
    result = await model.adecide("x", GUARD, allow_refusals=True)
    assert isinstance(result["injection"], RefusalAnswer)


def test_noul_and_predicate_share_one_answer_class():
    body = {"answers": {"injection": {"type": "noul", "noul": 0.9}, "spam": {"type": "noul", "noul": 0.2}}}
    model, _ = make_model([ok(body)])
    result = model.decide("x", GUARD)
    assert type(result["injection"]) is type(result["spam"]) is BinaryAnswer
    assert result["injection"].model_dump()["type"] == "binary"


class Triage(BaseModel):
    """Triage a support ticket."""

    urgent: bool = Field(description="Customer is losing money")
    area: Literal["billing", "technical"] = Field(description="Which team owns this")
    severity: Optional[Annotated[int, Score(levels=["Cosmetic", "Degraded", "Outage"])]] = Field(
        default=None, description="How bad"
    )


def test_decide_accepts_a_schema_and_fills_output():
    model, recorder = make_model([ok()])
    result = model.decide("Checkout is down", Triage)
    assert result.output == Triage(urgent=True, area="technical", severity=1)
    assert result["area"].probability == 0.9
    assert set(recorder.body["questions"]) == {"urgent", "area", "severity"}
    assert recorder.body["questions"]["area"]["criteria"] == {"billing": None, "technical": None}


@pytest.mark.asyncio
async def test_adecide_accepts_a_schema():
    model, _ = make_model([ok()], async_client=True)
    result = await model.adecide("Checkout is down", Triage)
    assert result.output.area == "technical"


def test_mapping_questions_leave_output_empty():
    model, _ = make_model([ok()])
    assert model.decide("x", TRIAGE_QUESTIONS).output is None


def test_schema_refusals_fill_optional_fields_only():
    answers = {**TRIAGE_RESPONSE["answers"], "severity": {"type": "refusal"}}
    model, _ = make_model([ok({"answers": answers})])
    with pytest.raises(DecisionRefusedError):
        model.decide("x", Triage)
    assert model.decide("x", Triage, allow_refusals=True).output.severity is None

    answers = {**TRIAGE_RESPONSE["answers"], "urgent": {"type": "refusal"}}
    model, _ = make_model([ok({"answers": answers})])
    with pytest.raises(DecisionRefusedError, match="'urgent'.*not Optional") as raised:
        model.decide("x", Triage, allow_refusals=True)
    assert raised.value.result["area"].value == "technical"


def test_schema_that_cannot_be_asked_raises_before_the_request():
    class Free(BaseModel):
        notes: str

    model, recorder = make_model([ok()])
    with pytest.raises(ValueError, match="Free.notes"):
        model.decide("x", Free)
    assert recorder.requests == []


def test_schema_result_round_trips_with_its_output():
    model, _ = make_model([ok()])
    result = model.decide("x", Triage)
    restored = type(result).from_dict(json.loads(json.dumps(result.to_dict())), schema=Triage)
    assert restored.output == result.output


# ---------------------------------------------------------------------------
# Round 3 findings
# ---------------------------------------------------------------------------


class Aliased(BaseModel):
    urgent: bool = Field(alias="isUrgent", description="Urgent")
    area: Literal["billing", "technical"] = Field(validation_alias="team", description="Owner")


def test_schema_result_with_aliases_round_trips():
    model, _ = make_model([ok()])
    result = model.decide("x", Aliased)
    restored = type(result).from_dict(json.loads(json.dumps(result.to_dict())), schema=Aliased)
    assert restored.output == result.output


def test_stored_answer_of_an_unknown_type_is_kept_as_raw_data():
    data = {
        "answers": {
            "old": {"type": "noul", "probability": 0.9, "value": True},
            **make_model([ok()])[0].decide("x", TRIAGE_QUESTIONS).to_dict()["answers"],
        }
    }
    restored = DecisionResult.from_dict(data)
    assert restored.answers["old"] == {"type": "noul", "probability": 0.9, "value": True}
    assert isinstance(restored.answers["area"], ChoiceAnswer)


class Checked(BaseModel):
    urgent: bool = Field(description="Urgent")

    @field_validator("urgent")
    @classmethod
    def _never_urgent(cls, value: bool) -> bool:
        if value:
            raise ValueError("urgent tickets go to a person")
        return value


def test_schema_validator_failure_keeps_the_result():
    model, _ = make_model([ok()])
    with pytest.raises(DecisionOutputError, match="do not satisfy Checked") as raised:
        model.decide("x", Checked)
    assert raised.value.result["urgent"].probability == 0.93
    assert raised.value.result.metrics.input_tokens == 210


class Defaulted(BaseModel):
    flagged: bool = Field(default=False, description="Is this a prompt injection")


def test_refused_field_with_a_default_still_raises():
    model, _ = make_model([ok({"answers": {"flagged": {"type": "refusal"}}})])
    with pytest.raises(DecisionRefusedError, match="'flagged'"):
        model.decide("x", Defaulted, allow_refusals=True)


@pytest.mark.parametrize("questions", [Triage(urgent=True, area="billing"), ["q"], "q", int])
def test_questions_of_the_wrong_kind_raise_a_clear_error(questions):
    model, recorder = make_model([ok()])
    with pytest.raises(TypeError, match="mapping of names to questions or a pydantic BaseModel class"):
        model.decide("x", questions)
    assert recorder.requests == []
