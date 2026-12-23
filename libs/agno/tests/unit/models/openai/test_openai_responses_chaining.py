"""Response storage and automatic conversation chaining are independent choices."""

import json

import httpx
import pytest
from openai import AsyncOpenAI, OpenAI

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.message import Message
from agno.models.openai.responses import OpenAIResponses


@pytest.fixture
def response_client():
    requests = []
    response = {
        "id": "resp_current",
        "object": "response",
        "created_at": 0,
        "model": "gpt-5.6-luna",
        "status": "completed",
        "error": None,
        "usage": None,
        "output": [
            {"type": "reasoning", "id": "rs_current", "summary": [], "encrypted_content": "encrypted-reasoning"},
            {
                "type": "function_call",
                "id": "fc_current",
                "call_id": "call_current",
                "name": "lookup",
                "arguments": "{}",
                "status": "completed",
            },
        ],
    }

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if payload.get("stream"):
            events = [
                {"type": "response.created", "response": response},
                {"type": "response.output_item.added", "output_index": 1, "item": response["output"][1]},
                {"type": "response.output_item.done", "output_index": 1, "item": response["output"][1]},
                {"type": "response.completed", "response": response},
            ]
            body = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json=response)

    return requests, httpx.MockTransport(handle)


async def _invoke(model, mode, messages, response_format=None):
    assistant = Message(role="assistant")
    if mode == "sync":
        results = [model.invoke(messages, assistant, response_format=response_format)]
    elif mode == "async":
        results = [await model.ainvoke(messages, assistant, response_format=response_format)]
    elif mode == "sync_stream":
        results = list(model.invoke_stream(messages, assistant, response_format=response_format))
    else:
        results = [
            result async for result in model.ainvoke_stream(messages, assistant, response_format=response_format)
        ]

    # Collect the provider state and tool calls that the next model iteration receives.
    provider_data = {}
    tool_calls = []
    for result in results:
        provider_data.update(result.provider_data or {})
        tool_calls.extend(result.tool_calls or [])
    return Message(role="assistant", provider_data=provider_data, tool_calls=tool_calls)


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
@pytest.mark.parametrize("store", [None, True, False])
@pytest.mark.parametrize("disable_chaining", [False, True])
@pytest.mark.parametrize("model_id", ["gpt-5.6-luna", "gpt-6-sol", "gpt-6.1-sol"])
async def test_storage_and_chaining_on_wire(response_client, mode, store, disable_chaining, model_id):
    requests, transport = response_client
    options = {"use_previous_response_id": False} if disable_chaining else {}
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id=model_id, store=store, client=client, async_client=async_client, **options)
            messages = [
                Message(role="system", content="Fresh documentation for this turn"),
                Message(role="user", content="Recent question", from_history=True),
                Message(
                    role="assistant",
                    content="Recent answer",
                    provider_data={"response_id": "resp_previous"},
                    from_history=True,
                ),
                Message(role="user", content="Follow-up question"),
            ]
            await _invoke(model, mode, messages)

    payload = requests[0]
    assert payload["store"] is (store is not False)
    if not disable_chaining and store is not False:
        assert payload["previous_response_id"] == "resp_previous"
        assert payload["instructions"] == "Fresh documentation for this turn"
        assert payload["input"] == [{"role": "user", "content": "Follow-up question"}]
    else:
        assert "previous_response_id" not in payload
        assert "instructions" not in payload
        assert [item["content"] for item in payload["input"]] == [message.content for message in messages]
        assert payload["include"].count("reasoning.encrypted_content") == 1
    assert "use_previous_response_id" not in payload


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_chained_run_sends_its_own_system_message(response_client, mode):
    """Instructions are not carried over previous_response_id, so a rebuilt system message must be sent again."""
    requests, transport = response_client
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            await _invoke(
                model, mode, [Message(role="system", content="Rule set A"), Message(role="user", content="First")]
            )
            await _invoke(
                model,
                mode,
                [
                    Message(role="system", content="Rule set B"),
                    Message(role="user", content="First", from_history=True),
                    Message(
                        role="assistant",
                        content="Reply",
                        provider_data={"response_id": "resp_first"},
                        from_history=True,
                    ),
                    Message(role="user", content="Second"),
                ],
            )

    assert "previous_response_id" not in requests[0]
    assert requests[1]["previous_response_id"] == "resp_first"
    assert [(payload["instructions"], payload["input"]) for payload in requests] == [
        ("Rule set A", [{"role": "user", "content": "First"}]),
        ("Rule set B", [{"role": "user", "content": "Second"}]),
    ]


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
@pytest.mark.parametrize("model_id", ["gpt-5.6-luna", "gpt-6-sol", "gpt-6.1-sol"])
async def test_stored_response_replays_reasoning_and_tool_calls(response_client, mode, model_id):
    requests, transport = response_client
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(
                id=model_id,
                store=True,
                use_previous_response_id=False,
                include=["message.output_text.logprobs"],
                client=client,
                async_client=async_client,
            )
            messages = [
                Message(role="system", content="Fresh instructions"),
                Message(role="user", content="Look it up"),
            ]
            assistant = await _invoke(model, mode, messages)
            assert assistant.provider_data["response_id"] == "resp_current"
            assert assistant.provider_data["reasoning_output"]["encrypted_content"] == "encrypted-reasoning"
            messages.extend([assistant, Message(role="tool", tool_call_id="call_current", content="Found it")])
            await _invoke(model, mode, messages)

    assert len(requests) == 2
    for payload in requests:
        assert payload["store"] is True
        assert "previous_response_id" not in payload
        assert payload["include"] == ["message.output_text.logprobs", "reasoning.encrypted_content"]
    items = requests[1]["input"]
    assert items[:2] == [
        {"role": "developer", "content": "Fresh instructions"},
        {"role": "user", "content": "Look it up"},
    ]
    assert [item["type"] for item in items[2:]] == ["reasoning", "function_call", "function_call_output"]
    assert items[2]["encrypted_content"] == "encrypted-reasoning"
    assert items[3]["call_id"] == items[4]["call_id"] == "call_current"
    assert items[4]["output"] == "Found it"
    assert model.include == ["message.output_text.logprobs"]


def test_background_storage_does_not_enable_chaining():
    model = OpenAIResponses(id="gpt-5.6-luna", store=False, background=True, use_previous_response_id=False)
    messages = [
        Message(role="assistant", content="Earlier answer", provider_data={"response_id": "resp_previous"}),
        Message(role="user", content="Follow-up"),
    ]
    params = model.get_request_params(messages)
    assert params["store"] is True
    assert "previous_response_id" not in params
    assert len(model._format_messages(messages)) == 2


@pytest.fixture
def stale_chain_client():
    """Reject any chained request as OpenAI does for an unknown previous_response_id."""
    requests = []
    response = {
        "id": "resp_new",
        "object": "response",
        "created_at": 0,
        "model": "gpt-5.6-luna",
        "status": "completed",
        "error": None,
        "usage": None,
        "output": [
            {
                "type": "message",
                "id": "msg_new",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": "Recovered", "annotations": []}],
            }
        ],
    }

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if "previous_response_id" in payload:
            body = {
                "error": {
                    "message": f"Previous response with id '{payload['previous_response_id']}' not found.",
                    "type": "invalid_request_error",
                    "param": "previous_response_id",
                    "code": None,
                }
            }
            return httpx.Response(400, json=body)
        if payload.get("stream"):
            events = [
                {"type": "response.created", "response": response},
                {"type": "response.completed", "response": response},
            ]
            body_text = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
            return httpx.Response(200, text=body_text, headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json=response)

    return requests, httpx.MockTransport(handle)


def _stale_chain_messages():
    return [
        Message(role="system", content="Instructions"),
        Message(role="user", content="Look it up", from_history=True),
        Message(
            role="assistant",
            provider_data={"response_id": "resp_stale"},
            tool_calls=[
                {
                    "id": "fc_old",
                    "call_id": "call_old",
                    "type": "function",
                    "function": {"name": "lookup", "arguments": "{}"},
                }
            ],
            from_history=True,
        ),
        Message(role="tool", tool_call_id="call_old", content="Found it", from_history=True),
        Message(role="assistant", content="Here it is", provider_data={"response_id": "resp_stale"}, from_history=True),
        Message(role="user", content="Thanks, and again?"),
    ]


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_stale_previous_response_id_is_retried_with_replayed_context(stale_chain_client, mode):
    requests, transport = stale_chain_client
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            messages = _stale_chain_messages()
            assistant = await _invoke(model, mode, messages)

    assert assistant.provider_data["response_id"] == "resp_new"
    assert [("previous_response_id" in payload) for payload in requests] == [True, False]
    assert requests[0]["input"] == [{"role": "user", "content": "Thanks, and again?"}]
    assert requests[0]["instructions"] == requests[1]["instructions"] == "Instructions"

    replayed = requests[1]["input"]
    assert [item.get("role") or item["type"] for item in replayed] == [
        "user",
        "function_call",
        "function_call_output",
        "assistant",
        "user",
    ]
    # The rejected ids are unknown to the server, so the replayed call must not carry one.
    assert "id" not in replayed[1]
    assert replayed[1]["call_id"] == replayed[2]["call_id"] == "call_old"
    assert requests[1]["store"] is True


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_other_bad_requests_are_not_retried(mode):
    from agno.exceptions import ModelProviderError

    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            400, json={"error": {"message": "Invalid value for 'tools'.", "type": "invalid_request_error"}}
        )

    transport = httpx.MockTransport(handle)
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            with pytest.raises(ModelProviderError, match="Invalid value"):
                await _invoke(model, mode, _stale_chain_messages())

    assert len(requests) == 1


async def test_missing_previous_response_is_not_retried_without_a_chain(stale_chain_client):
    """A user-supplied previous_response_id in request_params is not something Agno can recover from."""
    from agno.exceptions import ModelProviderError

    requests, transport = stale_chain_client
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        model = OpenAIResponses(id="gpt-4.1-mini", client=client, request_params={"previous_response_id": "resp_user"})
        with pytest.raises(ModelProviderError, match="not found"):
            await _invoke(model, "sync", [Message(role="user", content="hi")])

    assert len(requests) == 1


@pytest.mark.parametrize("mode", ["sync", "async"])
async def test_count_tokens_counts_the_whole_history_despite_stored_response_ids(mode):
    """A count call carries no previous_response_id, so it must not drop what a chained request
    would leave to the server - otherwise the input is empty and the API rejects it."""
    requests = []

    def handle(request):
        requests.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"object": "response.input_tokens", "input_tokens": 123})

    transport = httpx.MockTransport(handle)
    messages = [
        Message(role="user", content="first question"),
        Message(role="assistant", content="first answer", provider_data={"response_id": "resp_1"}),
        Message(role="user", content="second question"),
    ]
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            if mode == "sync":
                counted = model.count_tokens(messages)
            else:
                counted = await model.acount_tokens(messages)

    assert counted == 123
    path, payload = requests[0]
    assert path.endswith("/responses/input_tokens")
    assert "previous_response_id" not in payload
    assert [item["content"] for item in payload["input"]] == ["first question", "first answer", "second question"]


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.parametrize("store", [None, False])
async def test_count_tokens_includes_the_system_message(mode, store):
    """The system message is counted whether it travels as instructions or as an input item."""
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"object": "response.input_tokens", "input_tokens": 123})

    transport = httpx.MockTransport(handle)
    messages = [Message(role="system", content="Rules"), Message(role="user", content="Hi")]
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", store=store, client=client, async_client=async_client)
            if mode == "sync":
                model.count_tokens(messages)
            else:
                await model.acount_tokens(messages)

    user_item = {"role": "user", "content": "Hi"}
    if store is False:
        assert requests[0]["input"] == [{"role": "developer", "content": "Rules"}, user_item]
        assert requests[0].get("instructions") is None
    else:
        assert requests[0]["input"] == [user_item]
        assert requests[0]["instructions"] == "Rules"


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
@pytest.mark.parametrize("system, expected", [("Rules", "Rules\n\nCustom"), (None, "Custom")])
async def test_request_params_instructions_keep_the_system_message(response_client, mode, system, expected):
    """Instructions set in request_params are added to the system message, not sent in its place."""
    requests, transport = response_client
    request_params = {"instructions": "Custom"}
    messages = [Message(role="user", content="Hi")]
    if system:
        messages.insert(0, Message(role="system", content=system))
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(
                id="gpt-5.6-luna", request_params=request_params, client=client, async_client=async_client
            )
            await _invoke(model, mode, messages)

    assert requests[0]["instructions"] == expected
    assert requests[0]["input"] == [{"role": "user", "content": "Hi"}]
    assert request_params == {"instructions": "Custom"}


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_a_lone_system_message_stays_in_the_input(response_client, mode):
    """The API rejects an empty input, so a system message with nothing beside it is sent as an item."""
    requests, transport = response_client
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            await _invoke(model, mode, [Message(role="system", content="Rules")])

    assert requests[0]["input"] == [{"role": "developer", "content": "Rules"}]
    assert "instructions" not in requests[0]


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_a_later_system_message_stays_in_the_input(response_client, mode):
    """Only the leading system message is sent again each run; a later one must stay in the stored input."""
    requests, transport = response_client
    messages = [
        Message(role="system", content="Rules"),
        Message(role="system", content="Given once"),
        Message(role="user", content="Hi"),
    ]
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            await _invoke(model, mode, messages)

    assert requests[0]["instructions"] == "Rules"
    assert requests[0]["input"] == [{"role": "developer", "content": "Given once"}, {"role": "user", "content": "Hi"}]


@pytest.mark.parametrize("mode", ["sync", "async"])
async def test_a_system_message_in_the_run_input_is_stored_by_the_chain(mode):
    """A system message passed to one run reaches the next one through the stored response."""
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        text = {"type": "output_text", "text": "ok", "annotations": []}
        output = {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed", "content": [text]}
        response = {"id": f"resp_{len(requests)}", "object": "response", "created_at": 0, "model": "gpt-5.6-luna"}
        return httpx.Response(200, json={**response, "status": "completed", "output": [output]})

    transport = httpx.MockTransport(handle)
    first_input = [Message(role="system", content="Given once"), Message(role="user", content="Hi")]
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            agent = Agent(
                model=OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client),
                db=InMemoryDb(),
                instructions="Rules",
                add_history_to_context=True,
                telemetry=False,
            )
            for run_input in (first_input, "Next"):
                if mode == "sync":
                    agent.run(run_input, session_id="s")
                else:
                    await agent.arun(run_input, session_id="s")

    assert [payload["instructions"] for payload in requests] == ["Rules", "Rules"]
    assert requests[0]["input"][0] == {"role": "developer", "content": "Given once"}
    assert requests[1]["previous_response_id"] == "resp_1"
    assert requests[1]["input"] == [{"role": "user", "content": "Next"}]


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_every_text_part_of_the_system_message_is_sent(response_client, mode):
    requests, transport = response_client
    parts = [{"type": "input_text", "text": "Rule one"}, {"type": "input_text", "text": "Rule two"}]
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            await _invoke(model, mode, [Message(role="system", content=parts), Message(role="user", content="Hi")])

    assert requests[0]["instructions"] == "Rule one\n\nRule two"
    assert requests[0]["input"] == [{"role": "user", "content": "Hi"}]


JSON_ITEM = {"role": "developer", "content": "Respond in JSON."}


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
@pytest.mark.parametrize(
    "response_format, store, user_content, adds_item",
    [
        ({"type": "json_object"}, None, "Hi", True),
        ({"type": "json_object"}, None, [{"type": "input_text", "text": "Hi"}], True),
        ({"type": "json_object"}, None, "Reply in JSON", False),
        ({"type": "json_object"}, None, [{"type": "input_text", "text": "Reply in JSON"}], False),
        ({"type": "json_object"}, False, "Hi", False),
        (None, None, "Hi", False),
    ],
)
async def test_json_mode_names_json_in_the_input(
    response_client, mode, response_format, store, user_content, adds_item
):
    """The API rejects json_object unless the input says json, and the system message is sent as instructions."""
    requests, transport = response_client
    messages = [Message(role="system", content="Reply with JSON fields"), Message(role="user", content=user_content)]
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", store=store, client=client, async_client=async_client)
            await _invoke(model, mode, messages, response_format=response_format)

    assert (JSON_ITEM in requests[0]["input"]) is adds_item
    assert requests[0]["input"][-1] == {"role": "user", "content": user_content}


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_json_mode_names_json_after_a_tool_call(response_client, mode):
    """A chained tool result request carries no message of its own to say json."""
    requests, transport = response_client
    messages = [Message(role="system", content="Reply with JSON fields"), Message(role="user", content="Hi")]
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            assistant = await _invoke(model, mode, messages, response_format={"type": "json_object"})
            messages += [assistant, Message(role="tool", tool_call_id="call_current", content="a json result")]
            await _invoke(model, mode, messages, response_format={"type": "json_object"})

    assert requests[1]["previous_response_id"] == "resp_current"
    assert [item.get("type") for item in requests[1]["input"]] == [None, "function_call_output"]
    assert requests[1]["input"][0] == JSON_ITEM


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_json_mode_survives_the_stale_chain_retry(stale_chain_client, mode):
    requests, transport = stale_chain_client
    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            await _invoke(model, mode, _stale_chain_messages(), response_format={"type": "json_object"})

    assert len(requests) == 2
    assert all(payload["input"].count(JSON_ITEM) == 1 for payload in requests)
