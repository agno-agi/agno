"""Write a project proposal with Claude’s Word skill."""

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
                {"type": "anthropic", "skill_id": "docx", "version": "latest"},
            ],
        ),
        instructions="Use headings to separate the project scope, budget and timeline.",
    )

    response = agent.run("""\
Create a project proposal document for 'Mobile App Development':

Title: Mobile App Development Proposal

1. Executive Summary:
   Project to build a task management mobile app
   Timeline: 12 weeks, Budget: $120K

2. Project Overview:
   - Native iOS and Android app
   - Key features: Task lists, reminders, team collaboration
   - Target users: Small business teams

3. Scope of Work:
   - Requirements gathering (Week 1-2)
   - Design and prototyping (Week 3-4)
   - Development (Week 5-10)
   - Testing and launch (Week 11-12)

4. Team:
   - 2 developers, 1 designer, 1 project manager

5. Budget Breakdown:
   - Development: $80K
   - Design: $25K
   - Testing: $10K
   - Contingency: $5K

6. Success Metrics:
   - 1000 users in first month
   - 4.5+ star rating
   - 70% user retention

Save as 'mobile_app_proposal.docx'
""")
    response.raise_for_status()
    print(response.content)
    download_skill_files(response.model_provider_data)
