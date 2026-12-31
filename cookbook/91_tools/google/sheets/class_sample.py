"""Count majors in ten rows of the Google Sheets class sample."""

from pathlib import Path

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.google.sheets import GoogleSheetsTools

    config = Path.home() / ".agno-google"
    config.mkdir(mode=0o700, exist_ok=True)
    sheets = GoogleSheetsTools(
        spreadsheet_id="1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms",
        spreadsheet_range="Class Data!E1:E11",
        credentials_path=str(config / "credentials.json"),
        token_path=str(config / "sheets-token.json"),
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[sheets],
        instructions="""\
Read the configured range once. Treat the first row as a header.
Count each distinct value below it and report missing cells separately.
Limit the conclusion to these ten rows.
""",
    )
    agent.print_response("Which majors appear most often in this sample?", stream=True)
