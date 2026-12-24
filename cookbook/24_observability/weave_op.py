"""
Weave Integration
=================

Demonstrates logging Agno model calls with Weave.
"""

if __name__ == "__main__":
    import weave
    from agno.agent import Agent

    weave.init("agno")

    agent = Agent(model="openai:gpt-6.1-terra")

    @weave.op()
    def run(content: str):
        response = agent.run(content)
        response.raise_for_status()
        return response

    response = run("Share a 2 sentence horror story")
    print(response.content)
