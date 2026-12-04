"""Super Agent runs a component it built in the conversation when a later message is input for it."""

from agno.os.manager.prompts import BUILDER_INSTRUCTIONS, MANAGER_INSTRUCTIONS


def test_super_agent_is_told_to_run_what_it_built_on_input_sent_for_it():
    said = " ".join(MANAGER_INSTRUCTIONS.split())
    # The list of components is in the system message, which a continued conversation is not sent
    # again: a component built in the conversation is known from the earlier turns.
    assert (
        "When someone sends input for a component published in this conversation, run it even if you could answer directly."
        in said
    )
    assert 'Start your reply with "From <component name>".' in said
    assert (
        'Use the name and ID from earlier in the conversation if it hasn\'t appeared in "Components you can run".'
        in said
    )
    assert "If it's still a draft, explain that it needs to be published before it can take input." in said
    assert "If someone asks a question, lead with the answer and keep it short." in said


def test_a_build_still_runs_an_agent_only_when_asked():
    # Platform Builder is the one that would run it, so it is the one that is told.
    assert "Run an agent or team only if the person asks." in " ".join(BUILDER_INSTRUCTIONS.split())
