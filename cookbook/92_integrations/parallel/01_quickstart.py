"""
Parallel Quickstart - Web Research Agent
========================================

The smallest possible Parallel-powered agent: give an Agent the Parallel
Search API and ask it something that needs fresh information from the web.

Parallel's Search API is built for agents - it takes a natural-language
objective and returns ranked excerpts the model can reason over directly,
so a single tool call is usually enough to ground an answer.

Prerequisites:
- pip install parallel-web
- Set PARALLEL_API_KEY and OPENAI_API_KEY.
"""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.tools.parallel import ParallelTools

    # ParallelTools enables the Search and Extract APIs by default.
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ParallelTools()],
    )

    agent.print_response(
        "What did Parallel (parallel.ai) launch most recently, and when?",
        stream=True,
    )
