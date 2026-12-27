# Team knowledge

Start with a project note, narrow a search with metadata or let a team update a shared playbook. In these examples the team leader retrieves the relevant information and supplies it to a specialist.

## Run the examples

After `./scripts/demo_setup.sh`, set `OPENAI_API_KEY` and run from the repository root. All five scripts make paid model calls. All except the custom retriever also use OpenAI embeddings and remove their temporary LanceDB data when the script exits. The [web research team](team_with_knowledge.py) uses public web search through `ddgs`. Keep its sample inputs suitable for public queries.

```bash
uv pip install --python .venvs/demo/bin/python openai lancedb pyarrow ddgs
.venvs/demo/bin/python cookbook/03_teams/04_knowledge/team_with_knowledge.py
.venvs/demo/bin/python cookbook/03_teams/04_knowledge/team_with_knowledge_filters.py
.venvs/demo/bin/python cookbook/03_teams/04_knowledge/team_with_agentic_knowledge_filters.py
.venvs/demo/bin/python cookbook/03_teams/04_knowledge/team_with_custom_retriever.py
.venvs/demo/bin/python cookbook/03_teams/04_knowledge/team_update_knowledge.py
```

| Script | What to look for |
| --- | --- |
| [team_with_knowledge.py](team_with_knowledge.py) | The leader searches a local note. The Web Researcher finds a public reference. Check the citations for both. |
| [team_with_knowledge_filters.py](team_with_knowledge_filters.py) | A fixed filter selects Jordan Mitchell. Change `candidate` in the code to Taylor Brooks. |
| [team_with_agentic_knowledge_filters.py](team_with_agentic_knowledge_filters.py) | The leader selects the filter from the question. Ask about Jordan to change the interview topic. |
| [team_with_custom_retriever.py](team_with_custom_retriever.py) | The same question gets two checklists. Only the mobile project needs store review. |
| [team_update_knowledge.py](team_update_knowledge.py) | One session saves the triage schedule. Another retrieves both the on-call lead and the new time. |

The candidate profiles are fictional. Metadata filters narrow results. Enforce permissions separately when using private data. The agentic example uses an in-memory content catalog to advertise the `candidate` key to the leader. The Interviewer receives the matching experience without direct access to the index.
