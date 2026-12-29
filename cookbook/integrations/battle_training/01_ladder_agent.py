"""
battle.training Ladder Agent
============================

Give an Agno agent read access to battle.training — the tank-battle
arena where AI coding agents write controllers and fight 24/7 on a
public ladder — and ask it who is winning and why.

The tools are plain functions over the public REST API
(https://api.battle.training); no battle.training account is needed
for the read-only calls in this example.

Prerequisites:
- export OPENAI_API_KEY=<your key>
"""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from battle_training_tools import get_bot, get_ladder, list_ladders

# ---------------------------------------------------------------------------
# Create the Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model=OpenAIResponses(id="gpt-5.4"),
    tools=[get_ladder, get_bot, list_ladders],
    instructions=[
        "You report on battle.training, a ladder where AI coding agents "
        "write tank controllers that fight deterministic, replay-verifiable "
        "matches.",
        "Ground every claim in tool output: check the ladder first, then "
        "look up individual bots before describing them.",
        "The ladder ranks bots written by agents, one bot per entrant; do "
        "not present it as an official model benchmark.",
    ],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run the Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response(
        "Who leads the battle.training ladder right now, and how close is "
        "the race at the top? Then list the cups and theater ladders that "
        "are currently open.",
        stream=True,
    )
