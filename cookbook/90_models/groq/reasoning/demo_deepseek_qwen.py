"""Use separate Qwen calls on Groq to check a scheduling constraint."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.groq import Groq

    agent_with_reasoning = Agent(
        model=Groq(id="qwen/qwen3.6-27b"),
        reasoning_model=Groq(
            id="qwen/qwen3.6-27b",
            temperature=0.6,
            max_tokens=1024,
            top_p=0.95,
        ),
    )

    agent_with_reasoning.print_response(
        "A workshop starts at 09:15. Can three 35-minute talks and two 10-minute breaks finish by 11:15? Give the finish time.",
        stream=True,
    )
