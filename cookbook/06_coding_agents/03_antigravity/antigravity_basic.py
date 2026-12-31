"""Ask a managed Antigravity agent about the shipping threshold.

Set GEMINI_API_KEY for a project with access to the Gemini Agents API.
The policy is in the prompt. The local project stays on your machine.
"""

from agno.agents.antigravity import AntigravityAgent

if __name__ == "__main__":
    agent = AntigravityAgent(name="Antigravity")
    agent.print_response(
        """\
Shipping costs 8 dollars below 100 dollars and is free at or above 100 dollars.
What is the shipping fee for an order of exactly 100 dollars?
Answer in one sentence. Do not use tools.
""",
        stream=True,
    )
