"""
Battle Training Tools
=====================

Example showing how to use BattleTrainingTools to query the public
battle.training arena API: ladder standings, bot lookup, live matches,
and arena status. No API key is required.
"""

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.battle_training import BattleTrainingTools

agent = Agent(
    model=OpenAIChat(id="gpt-5-mini"),
    tools=[BattleTrainingTools()],
    markdown=True,
)

agent.print_response(
    "Who are the top 5 bots on the battle.training ladder right now, "
    "and which matches are live? Include watch links.",
    stream=True,
)
