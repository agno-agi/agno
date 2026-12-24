"""Use Claude's hosted code execution tool to calculate statistics."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    agent = Agent(
        model=Claude(id="claude-sonnet-4-6", betas=["code-execution-2025-08-25"]),
        tools=[{"type": "code_execution_20250825", "name": "code_execution"}],
    )

    agent.print_response(
        "Use Python in the code execution tool to compute the mean and population "
        "standard deviation of the integers 1 through 10. Round to three decimals.",
        stream=True,
    )
