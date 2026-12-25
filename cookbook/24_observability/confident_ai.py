"""Group two agent calls into a single support turn in Confident AI."""

if __name__ == "__main__":
    from agno.agent import Agent
    from confident_trace import init, shutdown, trace_context, turn

    init()
    try:
        agent = Agent(model="openai:gpt-6.1-terra")
        with (
            trace_context(
                tags=["cookbook"], metadata={"environment": "demo"}, user_id="user-42"
            ),
            turn("support-turn", thread_id="chat-42"),
        ):
            draft = agent.run("Tell a customer their order A42 shipped on Tuesday.")
            draft.raise_for_status()
            print(draft.content)

            # A shared trace groups calls but does not supply conversation history.
            reply = agent.run(f"Shorten this reply to one sentence:\n{draft.content}")
            reply.raise_for_status()
            print(reply.content)
    finally:
        shutdown()
