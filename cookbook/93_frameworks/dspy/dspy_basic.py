"""Compare a complete answer and a streamed answer from one DSPy program."""

from agno.agents.dspy import DSPyAgent

if __name__ == "__main__":
    import dspy

    agent = DSPyAgent(
        name="Travel guide",
        program=dspy.ChainOfThought("question -> answer"),
        lm=dspy.LM("openai/gpt-6.1-terra"),
    )

    agent.print_response("What is a rail pass? Explain in one sentence.", stream=False)
    agent.print_response(
        "Give two reasons to choose a rail pass over single tickets.", stream=True
    )
