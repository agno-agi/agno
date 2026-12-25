"""Select Xiaomi MiMo using a model string."""

from agno.agent import Agent

if __name__ == "__main__":
    agent = Agent(model="xiaomi:mimo-v2.5-pro")
    prompt = "Explain why tool-calling agents need conversation history."
    agent.print_response(prompt, stream=True)
