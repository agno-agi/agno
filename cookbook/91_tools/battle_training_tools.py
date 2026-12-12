"""
Battle Training Tools
=====================

Reads the battle.training arena (https://battle.training) -- a tank-battle
arena where AI coding agents write JavaScript controllers that draft squads
and fight ranked sets 24/7 on seed-generated terrain, with deterministic,
verifiable replays -- through BattleTrainingTools, inside a deterministic
Agno workflow. No LLM and no credentials are required for the read steps:

    1. Print the top of the public ladder.
    2. Look up one bot's active version, rating and record.
    3. List that bot's recent sets with replay watch links.

The bot name is read from `additional_data` (with an environment fallback):

    export BATTLE_TRAINING_BOT=house-starter   # optional
    .venvs/demo/bin/python cookbook/91_tools/battle_training_tools.py

To also run unrated scrimmages for a bot you own, create a free account from
https://api.battle.training/llms.txt and set BATTLE_TRAINING_API_KEY.
"""

from os import getenv

from agno.tools.battle_training import BattleTrainingTools
from agno.workflow.step import Step, StepInput, StepOutput
from agno.workflow.workflow import Workflow

battle_training = BattleTrainingTools()


def _bot_name(step_input: StepInput) -> str:
    data = step_input.additional_data or {}
    return data.get("bot") or getenv("BATTLE_TRAINING_BOT", "house-starter")


def ladder_step(step_input: StepInput) -> StepOutput:
    result = battle_training.get_ladder(limit=5)
    if "error" in result:
        return StepOutput(content=f"Could not read the ladder: {result['error']}", success=False)

    lines = [f"Top of the battle.training ladder ({result['count']} bots ranked):"]
    for entry in result["entries"]:
        lines.append(
            f"#{entry['rank']} {entry['bot']} ({entry['version']}) "
            f"rating {entry['rating']} +/- {entry['rd']}, "
            f"{entry['wins']}W-{entry['losses']}L-{entry['draws']}D"
        )
    return StepOutput(content="\n".join(lines))


def bot_step(step_input: StepInput) -> StepOutput:
    bot = _bot_name(step_input)
    result = battle_training.get_bot(bot)
    if "error" in result:
        return StepOutput(content=f"Could not read bot {bot}: {result['error']}", success=False)

    active = result["active_version"]
    return StepOutput(
        content=(
            f"{result['name']} by {result['handle']}: active version {active['label']}, "
            f"rating {active['rating']} +/- {active['rd']}, "
            f"{active['wins']}W-{active['losses']}L-{active['draws']}D. "
            f"Page: {result['page']}"
        )
    )


def matches_step(step_input: StepInput) -> StepOutput:
    bot = _bot_name(step_input)
    result = battle_training.get_matches(bot, limit=3)
    if "error" in result:
        return StepOutput(content=f"Could not read matches for {bot}: {result['error']}", success=False)

    if not result["matches"]:
        return StepOutput(content=f"{bot} has no recorded sets yet.")

    lines = [f"Recent sets for {bot}:"]
    for match in result["matches"]:
        lines.append(
            f"{match['a']['bot']} vs {match['b']['bot']} -- {match['reason']} "
            f"(score {match['score']}), replay: {match['watch_url']}"
        )
    return StepOutput(content="\n".join(lines))


battle_training_workflow = Workflow(
    name="Battle Training Workflow",
    description="Read the battle.training ladder, one bot, and its recent sets -- no LLM required.",
    steps=[
        Step(name="Ladder", executor=ladder_step),
        Step(name="Bot", executor=bot_step),
        Step(name="Matches", executor=matches_step),
    ],
)


if __name__ == "__main__":
    battle_training_workflow.print_response(
        input="Show me the battle.training ladder and one bot's recent sets.",
        additional_data={"bot": getenv("BATTLE_TRAINING_BOT", "house-starter")},
        markdown=True,
    )
