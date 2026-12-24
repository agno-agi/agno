"""Create three renewable energy slides with Claude’s PowerPoint skill."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    if __package__:
        from ._files import download_skill_files
    else:
        from _files import download_skill_files

    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-6",
            skills=[
                {"type": "anthropic", "skill_id": "pptx", "version": "latest"},
            ],
        ),
        instructions="Use the PowerPoint skill. Make each slide easy to scan.",
    )

    response = agent.run(
        "Create a three-slide presentation about renewable energy. "
        "Cover solar, wind and storage. Save it as renewables.pptx."
    )
    response.raise_for_status()
    print(response.content)
    download_skill_files(response.model_provider_data)
