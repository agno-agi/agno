"""Ask Parallel for a cited report and retrieve it by task ID."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.tools.parallel import ParallelTools

    research_tools = ParallelTools(
        enable_search=False,
        enable_extract=False,
        enable_task=True,
        default_processor="base",
        default_output_schema={"type": "text"},
    )

    research_agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[research_tools],
        tool_call_limit=2,
        instructions="""\
Create one research task. Fetch its result using the returned run ID.
Report the ID if the task is still pending. Do not start another task.
Present the findings and list the sources behind each claim.
""",
    )

    research_agent.print_response(
        "Research the current AI web-research API market: who the main "
        "providers are, how they price, and how they differ. Cite sources.",
        stream=True,
    )
