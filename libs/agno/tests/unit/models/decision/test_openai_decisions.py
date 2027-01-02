import json
from typing import Any, Dict, List

import httpx
import pytest

pytest.importorskip("openai.resources.decisions", reason="requires openai>=3.26.0, the first release with Decisions")

from agno.exceptions import ModelAuthenticationError, ModelProviderError, ModelRateLimitError
from agno.models.decision import BinaryAnswer, Choice, Noul, Predicate, RefusalAnswer, Score
from agno.models.openai import OpenAIDecisions

QUESTIONS = {
    "damaged": Noul(instructions="Is the product damaged", yes="Crack, tear or dent", no="Looks intact"),
    "department": Choice(instructions="Who handles it", options={"billing": "Refunds", "technical": None}),
    "severity": Score(instructions="How severe", levels={"Cosmetic": "Looks only", "Blocking": None}),
}

RESPONSE = {
    "model": "gpt-6-luna-2026-09-29",
    "answers": [
        {"type": "predicate", "name": "damaged", "probability": 0.92},
        {
            "type": "choice",
            "name": "department",
            "choice": "billing",
            "probabilities": [{"value": "billing", "probability": 0.95}, {"value": "technical", "probability": 0.05}],
            "confidence": 0.93,
        },
        {
            "type": "score",
            "name": "severity",
            "score": 0.4,
            "probabilities": [
                {"label": "Cosmetic", "value": 0, "probability": 0.6},
                {"label": "Blocking", "value": 1, "probability": 0.4},
            ],
            "confidence": 0.5,
        },
    ],
    "usage": {
        "input_tokens": 100,
        "input_tokens_details": {"cache_write_tokens": 0, "cached_tokens": 40},
        "output_tokens": 3,
        "output_tokens_details": {"reasoning_tokens": 2},
        "total_tokens": 103,
    },
}


def make_model(responses: List[httpx.Response], async_client: bool = False, **kwargs):
    requests: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return responses[min(len(requests), len(responses)) - 1]

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport) if async_client else httpx.Client(transport=transport)
    return OpenAIDecisions(api_key="sk-test", http_client=client, max_retries=0, **kwargs), requests


def body(requests: List[httpx.Request]) -> Dict[str, Any]:
    return json.loads(requests[-1].content)


def test_request_params_are_passed_to_the_sdk():
    model, requests = make_model([httpx.Response(200, json=RESPONSE)], request_params={"prompt_cache_key": "tenant-1"})
    model.decide("x", QUESTIONS)
    assert body(requests)["prompt_cache_key"] == "tenant-1"


def test_request_translates_to_openai_format():
    model, requests = make_model([httpx.Response(200, json=RESPONSE)])
    model.decide({"order": 42}, QUESTIONS)

    assert requests[0].url.path == "/v1/decisions"
    assert body(requests) == {
        "model": "gpt-6-luna",
        "input": '{\n  "order": 42\n}',
        "questions": [
            {
                "type": "predicate",
                "name": "damaged",
                "instructions": "Is the product damaged\nYes means: Crack, tear or dent\nNo means: Looks intact",
            },
            {
                "type": "choice",
                "name": "department",
                "instructions": "Who handles it",
                "choices": [{"value": "billing", "description": "Refunds"}, {"value": "technical"}],
            },
            {
                "type": "score",
                "name": "severity",
                "instructions": "How severe",
                "levels": [{"label": "Cosmetic", "description": "Looks only"}, {"label": "Blocking"}],
            },
        ],
    }


def test_list_state_becomes_user_message():
    model, requests = make_model([httpx.Response(200, json=RESPONSE)])
    model.decide(["first", "second"], QUESTIONS)
    assert body(requests)["input"] == [
        {
            "role": "user",
            "content": [{"type": "input_text", "text": "first"}, {"type": "input_text", "text": "second"}],
        }
    ]


def test_response_translates_back():
    model, _ = make_model([httpx.Response(200, json=RESPONSE)])
    result = model.decide("x", QUESTIONS)

    assert (result["damaged"].probability, result["damaged"].value) == (0.92, True)
    assert result["department"].value == "billing"
    assert result["department"].probabilities == {"billing": 0.95, "technical": 0.05}
    assert (result["severity"].level, result["severity"].label, result["severity"].value) == (0, "Cosmetic", 0.4)
    assert result["severity"].probabilities == {"Cosmetic": 0.6, "Blocking": 0.4}
    assert result.metrics is not None
    assert (result.metrics.input_tokens, result.metrics.total_tokens, result.metrics.cache_read_tokens) == (
        100,
        103,
        40,
    )
    assert result.metrics.reasoning_tokens == 2
    assert result.metrics.cost == pytest.approx((60 * 0.1 + 40 * 0.01 + 3 * 0.5) / 1e6)
    assert result.metrics.priced_calls == 1


def test_refusal():
    refused = dict(RESPONSE, answers=[*RESPONSE["answers"][1:], {"type": "refusal", "name": "damaged"}])
    model, _ = make_model([httpx.Response(200, json=refused)])
    assert isinstance(model.decide("x", QUESTIONS, allow_refusals=True)["damaged"], RefusalAnswer)


def test_auth_error():
    model, _ = make_model([httpx.Response(401, json={"error": {"message": "Incorrect API key"}})])
    with pytest.raises(ModelAuthenticationError, match="Incorrect API key"):
        model.decide("x", QUESTIONS)


def test_rate_limit_is_retried_by_agno():
    model, requests = make_model(
        [httpx.Response(429, json={"error": {"message": "Rate limit"}})], retries=1, delay_between_retries=0
    )
    with pytest.raises(ModelRateLimitError, match="Rate limit"):
        model.decide("x", QUESTIONS)
    assert len(requests) == 2


async def test_adecide():
    model, requests = make_model([httpx.Response(200, json=RESPONSE)], async_client=True)
    result = await model.adecide("x", QUESTIONS)
    assert result["department"].value == "billing"
    assert body(requests)["questions"][0]["type"] == "predicate"


def test_noul_and_predicate_both_map_to_predicate():
    model, requests = make_model([httpx.Response(200, json=RESPONSE), httpx.Response(200, json=RESPONSE)])
    noul_result = model.decide("x", QUESTIONS)
    predicate_questions = dict(QUESTIONS, damaged=Predicate(instructions="Is the product damaged"))
    predicate_result = model.decide("x", predicate_questions)
    assert body(requests)["questions"][0] == {
        "type": "predicate",
        "name": "damaged",
        "instructions": "Is the product damaged",
    }
    assert noul_result["damaged"] == BinaryAnswer(probability=0.92, value=True)
    assert predicate_result["damaged"] == BinaryAnswer(probability=0.92, value=True)


def _with_answer(index: int, **changes: Any) -> Dict[str, Any]:
    answers = [dict(a) for a in RESPONSE["answers"]]
    answers[index].update(changes)
    return dict(RESPONSE, answers=answers)


@pytest.mark.parametrize(
    "response, message",
    [
        (_with_answer(1, choice="marketing"), "'marketing' is not one of the options"),
        (
            _with_answer(2, probabilities=[{"label": "Cosmetic", "value": 0, "probability": 1.0}]),
            "expected level indices",
        ),
    ],
)
def test_answer_that_does_not_match_the_question_raises(response, message):
    model, _ = make_model([httpx.Response(200, json=response)])
    with pytest.raises(ModelProviderError, match=message):
        model.decide("x", QUESTIONS)


def test_request_params_the_sdk_does_not_know_are_sent_in_the_body():
    model, requests = make_model([httpx.Response(200, json=RESPONSE)], request_params={"not_an_sdk_argument": 1})
    model.decide("x", QUESTIONS)
    assert body(requests)["not_an_sdk_argument"] == 1


@pytest.mark.parametrize("payload", [[1, 2], {"answers": {"damaged": 1}}, {"answers": [0.9]}])
def test_response_of_the_wrong_shape_is_a_provider_error(payload):
    model, _ = make_model([httpx.Response(200, json=payload)])
    with pytest.raises(ModelProviderError):
        model.decide("x", QUESTIONS)


@pytest.mark.asyncio
async def test_http_client_of_the_wrong_kind_raises():
    model, _ = make_model([httpx.Response(200, json=RESPONSE)])
    with pytest.raises(TypeError, match="needs an httpx.AsyncClient"):
        await model.adecide("x", QUESTIONS)


def test_cut_off_json_body_is_a_retried_provider_error():
    cut_off = httpx.Response(200, content=b'{"answers": [{"type": "pred', headers={"content-type": "application/json"})
    model, requests = make_model([cut_off, httpx.Response(200, json=RESPONSE)], retries=2, delay_between_retries=0)
    assert model.decide("x", QUESTIONS)["department"].value == RESPONSE["answers"][1]["choice"]
    assert len(requests) == 2


@pytest.mark.asyncio
async def test_async_cut_off_json_body_is_a_provider_error():
    cut_off = httpx.Response(200, content=b'{"answers": [', headers={"content-type": "application/json"})
    model, _ = make_model([cut_off], async_client=True)
    with pytest.raises(ModelProviderError, match="not JSON"):
        await model.adecide("x", QUESTIONS)
