# Search a team's knowledge

## Check the retriever without a model

[Choose a release checklist](team_with_custom_retriever.py) using the project ID in the run's dependencies. From the repository root in an activated environment, compare two projects.

```bash
uv pip install -e libs/agno
python cookbook/03_teams/04_knowledge/team_with_custom_retriever.py --search general
python cookbook/03_teams/04_knowledge/team_with_custom_retriever.py --search mobile
```

Only the mobile release needs store review. Try `--search desktop` for a missing checklist. These commands run locally without credentials.

## Give the checklist to a planner

Set `OPENAI_API_KEY` for the remaining commands. The leader and members can make paid requests. Run the same question twice in one script. The first request uses the general checklist and the second passes the mobile project ID.

```bash
uv pip install openai
python cookbook/03_teams/04_knowledge/team_with_custom_retriever.py
```

## Search a local index

The next four scripts send sample documents and queries to OpenAI for embedding. They create temporary LanceDB indexes and remove them on exit. The web research example can also send queries to public search services through `ddgs`. Use sample data suitable for public queries.

```bash
uv pip install lancedb pyarrow ddgs
python cookbook/03_teams/04_knowledge/team_with_knowledge.py
python cookbook/03_teams/04_knowledge/team_with_knowledge_filters.py
python cookbook/03_teams/04_knowledge/team_with_agentic_knowledge_filters.py
python cookbook/03_teams/04_knowledge/team_update_knowledge.py
```

| Script | What to look for |
| --- | --- |
| [team_with_knowledge.py](team_with_knowledge.py) | The leader searches a local note. The Web Researcher finds a public reference. Check the citations for both. |
| [team_with_knowledge_filters.py](team_with_knowledge_filters.py) | A fixed filter selects Jordan Mitchell. Change `candidate` in the code to Taylor Brooks. |
| [team_with_agentic_knowledge_filters.py](team_with_agentic_knowledge_filters.py) | The leader selects the filter from the question. Ask about Jordan to change the interview topic. |
| [team_update_knowledge.py](team_update_knowledge.py) | One session saves the triage schedule. Another retrieves both the on-call lead and the new time. |

The candidate profiles are fictional. Metadata filters narrow results. Enforce permissions separately when using private data. The agentic example uses an in-memory content catalog to advertise the `candidate` key to the leader. The Interviewer receives the matching experience without direct access to the index.
