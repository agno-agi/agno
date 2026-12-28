import json
from typing import List

import httpx
import pytest

from agno.exceptions import ModelAuthenticationError, ModelProviderError
from agno.models.decision import BinaryAnswer, Choice, ChoiceAnswer, Noul, Score
from agno.models.google.decisions import GeminiDecisions

QUESTIONS = {
    "damaged": Noul(instructions="Did the item arrive damaged?", yes="Broken or faulty", no="Intact"),
    "topic": Choice(instructions="What is this about?", options={"billing": "Charges", "shipping": None}),
    "churn": Score(instructions="Churn risk", levels=["No signal", "Mild frustration", "Threatens to cancel"]),
}

RESPONSE = {
    "answers": {
        "damaged": {"type": "noul", "noul": 0.97, "confidence": 0.97},
        "topic": {
            "type": "choice",
            "choice": "shipping",
            "probabilities": {"billing": 0.01, "shipping": 0.99},
            "confidence": 0.99,
        },
        "churn": {
            "type": "score",
            "score": 1.12,
            "legend": {"0": "No signal", "1": "Mild frustration", "2": "Threatens to cancel"},
            "probabilities": {"0": 0.03, "1": 0.82, "2": 0.15},
            "confidence": 0.82,
        },
    },
    "usage": {
        "total_input_tokens": 100,
        "input_tokens_by_modality": [{"modality": "text", "tokens": 100}],
        "total_output_tokens": 0,
        "total_tokens": 100,
    },
}


def make_model(response: httpx.Response):
    requests: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return response

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GeminiDecisions(api_key="g-key", http_client=client), requests


def test_request_uses_gemini_format():
    model, requests = make_model(httpx.Response(200, json=RESPONSE))
    model.decide({"order": 42}, QUESTIONS)

    request = requests[0]
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/decisions"
    assert request.headers["x-goog-api-key"] == "g-key"
    assert "Authorization" not in request.headers
    assert json.loads(request.content) == {
        "model": "gemini-decision-1",
        "input": '{\n  "order": 42\n}',
        "questions": {
            "damaged": {
                "type": "noul",
                "instructions": "Did the item arrive damaged?",
                "criteria": {"true_description": "Broken or faulty", "false_description": "Intact"},
            },
            "topic": {
                "type": "choice",
                "instructions": "What is this about?",
                "criteria": {"billing": "Charges", "shipping": ""},
            },
            "churn": {
                "type": "score",
                "instructions": "Churn risk",
                "criteria": ["No signal", "Mild frustration", "Threatens to cancel"],
            },
        },
    }


def test_list_state_is_joined_with_newlines():
    model, requests = make_model(httpx.Response(200, json=RESPONSE))
    model.decide(["first", "second"], QUESTIONS)
    assert json.loads(requests[0].content)["input"] == "first\nsecond"


def test_response_and_usage_are_parsed():
    model, _ = make_model(httpx.Response(200, json=RESPONSE))
    result = model.decide("The mug arrived cracked.", QUESTIONS)

    assert result["damaged"] == BinaryAnswer(probability=0.97, value=True, confidence=0.97)
    assert result["topic"] == ChoiceAnswer(
        value="shipping", probabilities={"billing": 0.01, "shipping": 0.99}, confidence=0.99
    )
    assert (result["churn"].label, result["churn"].level, result["churn"].value) == ("Mild frustration", 1, 1.12)
    assert result.metrics is not None
    assert (result.metrics.input_tokens, result.metrics.output_tokens, result.metrics.total_tokens) == (100, 0, 100)


def test_safety_block_is_a_provider_error():
    model, _ = make_model(httpx.Response(400, json={"error": {"code": "safety", "message": "Input was blocked"}}))
    with pytest.raises(ModelProviderError, match="Input was blocked"):
        model.decide("x", QUESTIONS)


def test_blocked_prompt_is_reported_and_not_retried():
    blocked = {"answers": {}, "prompt_feedback": {"block_reason": "safety", "block_reason_message": "Unsafe input"}}
    model, requests = make_model(httpx.Response(200, json=blocked))
    model.retries = 2
    model.delay_between_retries = 0
    with pytest.raises(ModelProviderError, match=r"blocked the prompt \(safety\): Unsafe input") as raised:
        model.decide("x", QUESTIONS)
    assert raised.value.status_code == 400
    assert len(requests) == 1


def test_to_dict_has_no_secrets():
    model = GeminiDecisions(api_key="k")
    assert model.to_dict() == {"name": "GeminiDecisions", "id": "gemini-decision-1", "provider": "Google"}


def test_invalid_api_key_is_an_authentication_error():
    body = {
        "error": {
            "code": 400,
            "message": "API key not valid. Please pass a valid API key.",
            "status": "INVALID_ARGUMENT",
            "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}],
        }
    }
    model, _ = make_model(httpx.Response(400, json=body))
    with pytest.raises(ModelAuthenticationError, match="API key not valid"):
        model.decide("x", QUESTIONS)


def test_model_falls_back_to_the_requested_id():
    model, _ = make_model(httpx.Response(200, json=RESPONSE))
    assert model.decide("x", QUESTIONS).model == "gemini-decision-1"


def test_chat_model_is_still_importable_from_the_package():
    pytest.importorskip("google.genai")
    from agno.models.google import Gemini
    from agno.models.google.gemini import Gemini as Direct

    assert Gemini is Direct
