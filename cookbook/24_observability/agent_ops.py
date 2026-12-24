"""
AgentOps Integration
====================

Demonstrates logging Agno model calls with AgentOps.
"""

if __name__ == "__main__":
    import agentops
    from agno.agent import Agent

    # Initialize AgentOps
    agentops.init()

    agent = Agent(model="openai:gpt-6.1-terra")

    response = agent.run("Share a 2 sentence horror story")
    response.raise_for_status()
    print(response.content)
