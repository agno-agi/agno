"""Keep only completed answers in the guides directory."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent

if __name__ == "__main__":
    guides = Path("tmp/guides")
    guides.mkdir(parents=True, exist_ok=True)

    # Agno can save error text too. Check the run before keeping its file.
    with TemporaryDirectory(dir=guides) as draft:
        path = Path(draft) / "guide.md"
        agent = Agent(
            model="openai:gpt-6.1-terra",
            save_response_to_file=str(path),
        )
        response = agent.run(
            "Write a short Markdown guide to Python virtual environments."
        )
        response.raise_for_status()
        if not response.content or path.read_text(encoding="utf-8") != response.content:
            raise RuntimeError("The file does not contain the expected answer.")

        saved = path.rename(guides / f"{response.run_id}.md")
        print("Saved guide:", saved)
