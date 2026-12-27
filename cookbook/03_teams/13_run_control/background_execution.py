"""Start a background team run and poll for its result or request cancellation."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run.base import RunStatus
from agno.team import Team


async def main(cancel: bool):
    researcher = Agent(
        name="Researcher",
        model="openai:gpt-6.1-terra",
        role="Find a familiar example for each law of thermodynamics.",
    )
    writer = Agent(
        name="Writer",
        model="openai:gpt-6.1-terra",
        role="Turn the examples into short explanations for students.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[researcher, writer],
        db=InMemoryDb(),
        instructions="""\
Ask the researcher for examples, then give them to the writer.
Return one sentence per law.
""",
    )

    run = await team.arun(
        "Explain the first three laws of thermodynamics.", background=True
    )
    if run.status == RunStatus.error:
        run.raise_for_status()
    if run.run_id is None:
        raise RuntimeError("Could not start a background run.")
    print(f"Run {run.run_id} is {run.status.value}")

    if cancel:
        await asyncio.sleep(1)
        requested = await team.acancel_run(run_id=run.run_id)
        print(f"Cancellation requested: {requested}")

    # A run can finish before cancellation reaches it. Read the stored outcome.
    for _ in range(90):
        await asyncio.sleep(1)
        result = await team.aget_run_output(
            run_id=run.run_id, session_id=run.session_id
        )
        if result is None or result.status in (RunStatus.pending, RunStatus.running):
            continue
        print(result.status.value)
        if result.status == RunStatus.cancelled:
            return
        result.raise_for_status()
        print(result.content)
        return

    raise TimeoutError("The team did not finish within 90 polls.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cancel", action="store_true", help="Request cancellation after one second."
    )
    asyncio.run(main(parser.parse_args().cancel))
