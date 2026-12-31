"""Change the temperature to compare the variety of short stories from Llama."""

from os import getenv

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.ollama import Ollama

    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    model = Ollama(host="http://localhost:11434", id="llama3.2")
    agent = Agent(model=model)
    prompt = "Tell a two-sentence mystery about a locked greenhouse."

    for temperature in (0.1, 0.9):
        model.options = {"temperature": temperature}
        print("Temperature", temperature)
        agent.print_response(prompt, stream=True)
