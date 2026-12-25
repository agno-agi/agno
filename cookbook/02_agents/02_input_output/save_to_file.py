"""Write each answer to a separate Markdown file and check the saved text."""

from pathlib import Path

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    save_response_to_file="tmp/guides/{run_id}.md",
)

if __name__ == "__main__":
    response = agent.run("Write a short Markdown guide to Python virtual environments.")
    response.raise_for_status()
    path = Path("tmp/guides") / f"{response.run_id}.md"
    if not response.content or path.read_text(encoding="utf-8") != response.content:
        raise RuntimeError("The file does not contain the expected answer.")
    print("Saved guide:", path)
