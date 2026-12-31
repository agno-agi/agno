"""Tests for the messages sent to the output model."""

from agno.agent._messages import get_messages_for_output_model
from agno.agent.agent import Agent
from agno.models.message import Message
from agno.run.messages import RunMessages


def test_output_model_prompt_replaces_the_instructions():
    agent = Agent(system_message_role="developer", output_model_prompt="Rewrite in French.")
    system_message = Message(role="developer", content="Reply in Spanish.")
    run_messages = RunMessages(
        system_message=system_message,
        messages=[system_message, Message(role="user", content="Hello"), Message(role="assistant", content="Hola")],
    )

    messages = get_messages_for_output_model(agent, run_messages)

    assert [(message.role, message.content) for message in messages] == [
        ("developer", "Rewrite in French."),
        ("user", "Hello"),
    ]


def test_output_model_prompt_leaves_a_system_input_message():
    agent = Agent(output_model_prompt="Rewrite in French.")
    system_message = Message(role="system", content="Use British spelling.")
    run_messages = RunMessages(
        messages=[system_message, Message(role="user", content="Hello"), Message(role="assistant", content="Hi")],
    )

    messages = get_messages_for_output_model(agent, run_messages)

    assert [(message.role, message.content) for message in messages] == [
        ("system", "Rewrite in French."),
        ("system", "Use British spelling."),
        ("user", "Hello"),
    ]
    assert system_message.content == "Use British spelling."


def test_output_model_gets_the_result_of_a_tool_that_ends_the_run():
    agent = Agent(output_model_prompt="Rewrite in French.")
    tool_call = {"id": "call_1", "type": "function", "function": {"name": "get_price", "arguments": "{}"}}
    run_messages = RunMessages(
        messages=[
            Message(role="user", content="Price?"),
            Message(role="assistant", tool_calls=[tool_call]),
            Message(role="tool", tool_call_id="call_1", content="42 euros"),
        ],
    )

    messages = get_messages_for_output_model(agent, run_messages)

    assert [message.role for message in messages] == ["system", "user", "assistant", "tool"]
