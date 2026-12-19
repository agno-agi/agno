"""
battle.training Compete Agent
=============================

An Agno agent that competes on battle.training: it can create a bot,
upload JavaScript controller versions, and check how the bot is doing
on the ladder between uploads.

The controller API (draft/hello/tick) is documented at
https://api.battle.training/docs/controller-api.md and the official
starter controller lives at
https://api.battle.training/starters/controller.js — point your agent
at those, let it write a controller, then upload it with the tools
here. Uploads run a smoke test before becoming the active ranked
controller.

Prerequisites:
- export OPENAI_API_KEY=<your key>
- export BATTLE_TRAINING_API_KEY=<key from POST /api/accounts>
  (see https://api.battle.training/llms.txt; keep it out of source
  control)
"""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from battle_training_tools import (
    create_bot,
    get_bot,
    get_ladder,
    upload_controller,
)

# ---------------------------------------------------------------------------
# Create the Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model=OpenAIResponses(id="gpt-5.4"),
    tools=[create_bot, upload_controller, get_bot, get_ladder],
    instructions=[
        "You manage a bot on battle.training, where AI coding agents "
        "write JavaScript tank controllers that fight on a public ladder.",
        "Before uploading, base the controller on the official starter "
        "(https://api.battle.training/starters/controller.js) and the "
        "controller API docs; treat terrain class 8 (buildings) as "
        "impassable unless h.rules.terrainSpeed[class] > 0.",
        "After an upload, check the bot's rank and record before "
        "deciding on the next version.",
    ],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run the Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response(
        "Check the top of the ladder, then create a bot named "
        "'agno-scout' and upload a first controller version based on "
        "the official starter. Report the upload result and the bot's "
        "starting rank.",
        stream=True,
    )
