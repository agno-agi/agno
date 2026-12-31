"""Stream a DeepSeek response and its reasoning events through LiteLLM."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    task = "Which decimal is larger, 9.11 or 9.9? Explain the comparison."

    agent = Agent(
        model=LiteLLM(id="deepseek/deepseek-v4-flash", temperature=None, top_p=None)
    )

    agent.print_response(task, stream=True, stream_events=True, show_reasoning=True)
