"""Find recently edited spreadsheets without reading their contents."""

from pathlib import Path

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.google.drive import GoogleDriveTools

    config = Path.home() / ".agno-google"
    config.mkdir(mode=0o700, exist_ok=True)
    drive = GoogleDriveTools(
        list_files=False,
        read_file=False,
        max_results=5,
        credentials_path=str(config / "credentials.json"),
        token_path=str(config / "drive-token.json"),
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[drive],
        instructions="""\
Search once with mimeType='application/vnd.google-apps.spreadsheet'.
Show the name and modification date of each match, newest first.
Mention if the search was incomplete or returned no files.
""",
    )
    agent.print_response("Which five spreadsheets changed most recently?", stream=True)
