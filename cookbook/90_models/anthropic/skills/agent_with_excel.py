"""Create a sales dashboard with Claude’s spreadsheet skill."""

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
            ],
        ),
        instructions="Use formulas for totals and label the chart axes.",
    )

    response = agent.run("""\
Create a sales dashboard for January 2026 with:
Sales data for 5 reps:
- Alice: 24 deals, $385K revenue, 65% close rate
- Bob: 19 deals, $298K revenue, 58% close rate
- Carol: 31 deals, $467K revenue, 72% close rate
- David: 22 deals, $356K revenue, 61% close rate
- Emma: 27 deals, $412K revenue, 68% close rate

Include:
1. Table with all metrics
2. Total revenue calculation
3. Bar chart showing revenue by rep
4. Quota attainment (quota: $350K per rep)
5. Conditional formatting (green if above quota, red if below)
Save as 'sales_dashboard.xlsx'
""")
    response.raise_for_status()
    print(response.content)
    download_skill_files(response.model_provider_data)
