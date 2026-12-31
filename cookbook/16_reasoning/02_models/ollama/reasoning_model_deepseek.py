"""Pair two local models to compare ethical arguments."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.ollama import Ollama

    agent = Agent(
        model=Ollama(host="http://localhost:11434", api_key=None, id="llama3.2:latest"),
        reasoning_model=Ollama(
            host="http://localhost:11434",
            api_key=None,
            id="deepseek-r1:14b",
            options={"num_predict": 4096},
        ),
    )
    agent.print_response(
        "A runaway trolley will hit five people unless you divert it onto a track with "
        "one person. Draw the two choices in ASCII, then compare the utilitarian and "
        "duty-based arguments.",
        stream=True,
    )
