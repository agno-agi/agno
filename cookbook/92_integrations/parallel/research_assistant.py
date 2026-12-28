"""Carry a research question across two turns with SQLite history and memory."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.tools.parallel import ParallelTools

    db = SqliteDb(db_file="tmp/parallel_assistant.db")

    research_tools = ParallelTools(
        enable_search=True,
        enable_extract=True,
        enable_task=True,
        default_processor="base",
    )

    assistant = Agent(
        name="Research Assistant",
        model="openai:gpt-6.1-terra",
        tools=[research_tools],
        db=db,
        add_history_to_context=True,
        num_history_runs=5,
        update_memory_on_run=True,
        instructions="""\
Use Search for facts and Extract to read a specific URL.
Start a research task only when explicitly asked for a deep report.
Remember what the user is researching across the conversation.
""",
    )

    user_id = "researcher@example.com"
    session_id = "parallel-research-session"

    assistant.print_response(
        "I'm evaluating web-research APIs for an agent we're building. "
        "Start by finding the main options.",
        stream=True,
        user_id=user_id,
        session_id=session_id,
    )

    assistant.print_response(
        "Of those, which support deep research with citations?",
        stream=True,
        user_id=user_id,
        session_id=session_id,
    )
