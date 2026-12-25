"""Let MiMo search the web while thinking is enabled."""

from agno.agent import Agent
from agno.models.xiaomi import MiMo
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model=MiMo(id="mimo-v2.5-pro", use_thinking=True), tools=[WebSearchTools()]
    )
    prompt = "Search the web for two recent news stories from France. Cite the sources."
    agent.print_response(prompt, stream=True, show_full_reasoning=True)
