"""
Flatverify Email Verification Tools
===================================

Demonstrates single-email and bulk email verification using Flatverify.

Requirements:
- A Flatverify API key from https://app.flatverify.com

Set the following environment variable (or pass the key to FlatverifyTools):

    export FLATVERIFY_API_KEY="your_api_key"
"""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.flatverify import FlatverifyTools

# ---------------------------------------------------------------------------
# Create the Agent
# ---------------------------------------------------------------------------
agent = Agent(
    name="Email Verification Assistant",
    model=OpenAIResponses(id="gpt-5.2"),
    tools=[FlatverifyTools()],
    instructions=[
        "Verify email addresses before adding them to an outreach list.",
        "Flag invalid, disposable, or risky catch-all addresses clearly.",
    ],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run the Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response(
        "Check if jordan.lee@shopify.com is safe to send and check my account quota."
    )
