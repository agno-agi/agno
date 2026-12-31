"""Check a typed shipping quote from Claude without giving it tools."""

from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from pydantic import BaseModel


class ShippingAnswer(BaseModel):
    fee: int
    explanation: str


if __name__ == "__main__":
    subtotal = 100
    with TemporaryDirectory() as workspace:
        agent = ClaudeAgent(
            model="claude-sonnet-5-5",
            cwd=workspace,
            tools=[],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
            output_schema=ShippingAnswer,
        )
        result = agent.run(
            "Shipping is free for orders of $100 or more and costs $5 otherwise. "
            f"Give the fee in whole dollars for a ${subtotal} order and explain why."
        )

    result.raise_for_status()
    answer = result.content
    if not isinstance(answer, ShippingAnswer):
        raise ValueError("Claude did not return a valid shipping quote.")

    # A well-formed answer can still use the wrong rate.
    expected = 0 if subtotal >= 100 else 5
    if answer.fee != expected:
        raise ValueError(f"Expected ${expected} shipping, received ${answer.fee}.")
    print(f"Shipping fee: ${answer.fee}")
    print(answer.explanation)
