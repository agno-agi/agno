"""Tests for the messages sent to the output model."""

from agno.models.message import Message
from agno.run.messages import RunMessages
from agno.team._messages import _get_messages_for_output_model
from agno.team.team import Team


def test_output_model_prompt_replaces_the_instructions():
    team = Team(members=[], system_message_role="developer", output_model_prompt="Rewrite in French.")
    system_message = Message(role="developer", content="Reply in Spanish.")
    run_messages = RunMessages(
        system_message=system_message,
        messages=[system_message, Message(role="user", content="Hello"), Message(role="assistant", content="Hola")],
    )

    messages = _get_messages_for_output_model(team, run_messages)

    assert [(message.role, message.content) for message in messages] == [
        ("developer", "Rewrite in French."),
        ("user", "Hello"),
    ]


def test_output_model_prompt_leaves_a_system_input_message():
    team = Team(members=[], output_model_prompt="Rewrite in French.")
    system_message = Message(role="system", content="Use British spelling.")
    run_messages = RunMessages(
        messages=[system_message, Message(role="user", content="Hello"), Message(role="assistant", content="Hi")],
    )

    messages = _get_messages_for_output_model(team, run_messages)

    assert [(message.role, message.content) for message in messages] == [
        ("system", "Rewrite in French."),
        ("system", "Use British spelling."),
        ("user", "Hello"),
    ]
    assert system_message.content == "Use British spelling."
