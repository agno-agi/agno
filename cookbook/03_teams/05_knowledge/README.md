# Team knowledge

Start with a project note, narrow a search with metadata or let a team update a shared playbook. In these examples the team leader retrieves the relevant information and supplies it to a specialist.

## Run the examples

After `./scripts/demo_setup.sh`, set `OPENAI_API_KEY` and run from the repository root. All five scripts make paid model calls. Examples 01, 02, 03 and 05 also use OpenAI embeddings and remove their temporary LanceDB data when the script exits. Example 01 uses public web search through `ddgs`. Keep its sample inputs suitable for public queries.

```bash
uv pip install --python .venvs/demo/bin/python openai lancedb pyarrow ddgs
.venvs/demo/bin/python cookbook/03_teams/05_knowledge/01_team_with_knowledge.py
.venvs/demo/bin/python cookbook/03_teams/05_knowledge/02_team_with_knowledge_filters.py
.venvs/demo/bin/python cookbook/03_teams/05_knowledge/03_team_with_agentic_knowledge_filters.py
.venvs/demo/bin/python cookbook/03_teams/05_knowledge/04_team_with_custom_retriever.py
.venvs/demo/bin/python cookbook/03_teams/05_knowledge/05_team_update_knowledge.py
```

| Script | What to look for |
| --- | --- |
| [01_team_with_knowledge.py](01_team_with_knowledge.py) | The leader searches a local note. The Web Researcher finds a public reference. Check the citations for both. |
| [02_team_with_knowledge_filters.py](02_team_with_knowledge_filters.py) | A fixed filter selects Jordan Mitchell. Change `candidate` in the code to Taylor Brooks. |
| [03_team_with_agentic_knowledge_filters.py](03_team_with_agentic_knowledge_filters.py) | The leader selects the filter from the question. Ask about Jordan to change the interview topic. |
| [04_team_with_custom_retriever.py](04_team_with_custom_retriever.py) | The same question gets two checklists. Only the mobile project needs store review. |
| [05_team_update_knowledge.py](05_team_update_knowledge.py) | One session saves the triage schedule. Another retrieves both the on-call lead and the new time. |

The candidate profiles are fictional. Metadata filters narrow results. Enforce permissions separately when using private data. The agentic example uses an in-memory content catalog to advertise the `candidate` key to the leader. The Interviewer receives the matching experience without direct access to the index.
