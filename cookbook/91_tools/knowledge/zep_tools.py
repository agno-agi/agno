"""Recall workshop preferences from a dedicated Zep thread using sync or async tools."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

PREFERENCE = "I prefer hands-on workshops in the morning."
QUESTION = "What workshop schedule would suit me?"


def workshop_agent(messages: str) -> Agent:
    if messages.startswith("Error"):
        raise SystemExit(messages)
    return Agent(
        model="openai:gpt-6.1-terra",
        dependencies={"messages": messages},
        add_dependencies_to_context=True,
        instructions="""\
Use only the preferences in the saved messages.
If no preference is recorded, ask for one.
""",
    )


def run_sync(user: str, thread: str, save: bool) -> None:
    from agno.tools.zep import ZepTools

    zep = ZepTools(user_id=user, session_id=thread)
    if save:
        result = zep.add_zep_message(role="user", content=PREFERENCE)
        if result.startswith("Error"):
            raise SystemExit(result)
        print(result)
    agent = workshop_agent(zep.get_zep_memory(memory_type="messages"))
    agent.print_response(QUESTION, stream=True)


async def run_async(user: str, thread: str, save: bool) -> None:
    from agno.tools.zep import ZepAsyncTools

    zep = ZepAsyncTools(user_id=user, session_id=thread)
    if save:
        result = await zep.add_zep_message(role="user", content=PREFERENCE)
        if result.startswith("Error"):
            raise SystemExit(result)
        print(result)
    agent = workshop_agent(await zep.get_zep_memory(memory_type="messages"))
    await agent.aprint_response(QUESTION, stream=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("user", help="Demo user ID, created if missing")
    parser.add_argument("thread", help="Dedicated demo thread ID, created if missing")
    parser.add_argument("--save", action="store_true", help="Append one preference")
    parser.add_argument("--use-async", action="store_true")
    args = parser.parse_args()
    if not args.user.strip() or not args.thread.strip():
        parser.error("Provide nonempty user and thread IDs.")
    if args.use_async:
        asyncio.run(run_async(args.user, args.thread, args.save))
    else:
        run_sync(args.user, args.thread, args.save)
