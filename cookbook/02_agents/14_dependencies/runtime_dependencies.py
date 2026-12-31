"""Build an async dependency from the current question and the last turn."""

import asyncio

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run.agent import RunInput
from agno.session.agent import AgentSession


async def describe_question(run_input: RunInput, session: AgentSession) -> str:
    previous = session.get_messages(last_n_runs=1, skip_roles=["system", "tool"])
    return (
        f"Question length: {len(run_input.input_content_string())} characters. "
        f"Messages in the last turn: {len(previous)}."
    )


agent = Agent(
    model="openai:gpt-6.1-terra",
    db=InMemoryDb(),
    dependencies={"question_context": describe_question},
    add_dependencies_to_context=False,
    instructions="""Start with this information about the request.
{question_context}
Then answer the question in one sentence.""",
)


async def main() -> None:
    for question in ("What is a dependency?", "When is a dependency resolved?"):
        result = await agent.arun(question, session_id="lesson")
        result.raise_for_status()
        print(result.content)


if __name__ == "__main__":
    asyncio.run(main())
