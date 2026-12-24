"""Calculate two Fibonacci statistics while keeping the sequence in a kernel variable."""

from agno.agent import Agent
from agno.tools.code import CodeMode

code = CodeMode()

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[code],
    instructions="""\
Compute the answer in Python and keep the list in a variable.
Print only the two statistics.
""",
)

if __name__ == "__main__":
    try:
        agent.print_response(
            "Build the first 200 Fibonacci numbers starting with 0 and 1. "
            "How many are even? How many digits does the largest one have?",
            session_id="code-mode-basic",
            stream=True,
        )
    finally:
        code.shutdown()
