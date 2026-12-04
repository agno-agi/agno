"""Super Agent runs a component it built in the conversation when a later message is input for it."""

from agno.os.manager.prompts import BUILDER_INSTRUCTIONS, MANAGER_INSTRUCTIONS


def test_super_agent_is_told_to_run_what_it_built_on_input_sent_for_it():
    said = " ".join(MANAGER_INSTRUCTIONS.split())
    # The list of components is in the system message, which a continued conversation is not sent
    # again: a component built in the conversation is known from the earlier turns.
    assert "When the person sends input for a component published in this conversation, run that component" in said
    assert 'even for a short answer, and start your reply with "From <component name>"' in said
    assert 'in your earlier turns even when it is missing from "Components you can run"' in said
    assert "A draft takes no input here: say it is a draft and needs publishing first, and do not run it." in said
    assert "Answer directly when a few lines will do." in said


def test_a_build_still_runs_an_agent_only_when_asked():
    # Platform Builder is the one that would run it, so it is the one that is told.
    assert "Run an agent or a team only if asked." in " ".join(BUILDER_INSTRUCTIONS.split())
