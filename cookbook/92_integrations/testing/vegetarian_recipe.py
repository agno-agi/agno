"""Let a simulated diner request a vegetarian recipe and a judge grade it."""

import asyncio

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses


async def evaluate() -> bool:
    import scenario

    # Scenario uses its own provider/model syntax for the simulated user and judge.
    scenario.configure(default_model="openai/gpt-4.1-mini")
    chef = Agent(
        # Replay the thread from Agno memory instead of chaining stored responses.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=InMemoryDb(),
        add_history_to_context=True,
        instructions="""\
Suggest a vegetarian dinner without meat or fish.
Ask at most two follow-up questions, then give an ingredient list and numbered cooking steps.""",
    )

    class RecipeAdapter(scenario.AgentAdapter):
        async def call(self, input: scenario.AgentInput) -> scenario.AgentReturnTypes:
            answer = await chef.arun(
                input=input.last_new_user_message_str(),
                session_id=input.thread_id,
            )
            answer.raise_for_status()
            if not isinstance(answer.content, str) or not answer.content.strip():
                raise RuntimeError("The chef returned no recipe or question.")
            return answer.content

    result = await scenario.run(
        name="Vegetarian dinner",
        description="A hungry diner wants a vegetarian dinner recipe.",
        agents=[
            RecipeAdapter(),
            scenario.UserSimulatorAgent(),
            scenario.JudgeAgent(
                criteria=[
                    "The chef asks at most two follow-up questions.",
                    "The chef provides a dinner recipe.",
                    "The recipe lists the ingredients.",
                    "The recipe includes step-by-step instructions.",
                    "The recipe is vegetarian and contains no meat or fish.",
                ]
            ),
        ],
    )
    return result.success


if __name__ == "__main__":
    if not asyncio.run(evaluate()):
        raise SystemExit("The dinner scenario failed. Review the judge's feedback.")
    print("The dinner recipe passed the scenario.")
