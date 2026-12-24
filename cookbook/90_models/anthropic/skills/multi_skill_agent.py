"""Generate a spreadsheet and a matching Word report in one Claude run."""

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
                {"type": "anthropic", "skill_id": "xlsx", "version": "latest"},
                {"type": "anthropic", "skill_id": "docx", "version": "latest"},
            ],
        ),
        instructions="Use the same figures in both documents. Verify the total before writing the summary.",
    )

    response = agent.run("""\
Create a sales report package with 2 documents:

1. EXCEL SPREADSHEET (sales_report.xlsx):
   - Q4 sales data: Oct $450K, Nov $520K, Dec $610K
   - Include a total formula
   - Add a simple bar chart

2. WORD DOCUMENT (sales_summary.docx):
   - Brief Q4 sales summary
   - Total sales: $1.58 million
   - Growth trend: Strong December performance
""")
    response.raise_for_status()
    print(response.content)
    download_skill_files(response.model_provider_data)
