"""Stream a DeepSeek response and its reasoning events through LiteLLM."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    task = "9.11 and 9.9 -- which is bigger?"

    agent = Agent(model=LiteLLM(id="deepseek/deepseek-reasoner"))

    agent.print_response(task, stream=True, stream_events=True, show_reasoning=True)
