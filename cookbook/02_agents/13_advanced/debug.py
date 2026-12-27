"""Enable debug logs for every run or just one request."""

from agno.agent import Agent

if __name__ == "__main__":
    prompt = "Suggest a name for a neighborhood book club."

    print("Debug logging for the entire agent")
    verbose = Agent(model="openai:gpt-6.1-terra", debug_mode=True)
    first = verbose.run(prompt)
    first.raise_for_status()
    print(first.content)

    print("Debug logging for one request")
    agent = Agent(model="openai:gpt-6.1-terra")
    second = agent.run(prompt, debug_mode=True)
    second.raise_for_status()
    print(second.content)
