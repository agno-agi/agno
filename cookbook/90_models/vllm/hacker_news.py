"""Use a Qwen model served by vLLM to review the top Hacker News stories."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.vllm import VLLM
    from agno.tools.hackernews import HackerNewsTools

    agent = Agent(
        model=VLLM(id="Qwen/Qwen2.5-7B-Instruct"),
        tools=[HackerNewsTools(enable_get_user_details=False)],
        instructions="""\
Look at the top five Hacker News stories and report any that cover AI.
Give the title and link for each match. If none qualify, say so.
""",
    )
    agent.print_response("Which of the current top stories are about AI?")
