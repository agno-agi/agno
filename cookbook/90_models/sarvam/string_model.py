"""Select Sarvam's Gemma model using a model string."""

from agno.agent import Agent

if __name__ == "__main__":
    agent = Agent(model="sarvam:gemma4")
    prompt = "Explain why tool-calling agents need conversation history."
    agent.print_response(prompt, stream=True)
