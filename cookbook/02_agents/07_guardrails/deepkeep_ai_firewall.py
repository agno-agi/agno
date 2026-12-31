"""Check a sample question and its answer with two DeepKeep firewalls."""

from os import getenv

from agno.agent import Agent
from agno.run import RunStatus


def setting(name: str) -> str:
    value = getenv(name)
    if not value:
        raise SystemExit(f"Set {name} before running this example.")
    return value


if __name__ == "__main__":
    for name in ("OPENAI_API_KEY", "DEEPKEEP_API_KEY", "DEEPKEEP_BASE_URL"):
        setting(name)
    input_id = setting("DEEPKEEP_INPUT_MODEL")
    output_id = setting("DEEPKEEP_OUTPUT_MODEL")

    from agno_deepkeep import DeepKeepGuardrail

    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Explain the concept to a new developer in two sentences.
Use a concrete example.
""",
        pre_hooks=[DeepKeepGuardrail(pre_model=input_id)],
        post_hooks=[DeepKeepGuardrail(post_model=output_id)],
    )
    response = agent.run("What is a Python virtual environment?")
    print("Run status:", response.status.value)
    # An error can still carry the rejected text in the run content.
    if response.status != RunStatus.completed:
        raise SystemExit("No reply. The check blocked the answer or the run failed.")
    print(response.content)
