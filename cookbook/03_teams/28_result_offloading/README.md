# Team result offloading

A member can return a long answer to a team leader. With `offload_tool_results=True`, results longer than 16,000 characters are saved and replaced in the conversation by a short preview and a result ID. The team can use `search_result` to locate a line and `read_result` to read a page. Each example sets a smaller threshold so you can see this with a small dataset.

## Run the examples

Use an activated environment from the repository root and set `OPENAI_API_KEY`. The model calls can incur charges. The examples generate their own data and use an in-memory SQLite database that lasts for one run.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/28_result_offloading/offload_member_results.py
python cookbook/03_teams/28_result_offloading/handing_a_result_to_a_member.py
python cookbook/03_teams/28_result_offloading/member_store_settings.py
```

- [Compare a short answer and a full inventory in the team leader’s messages](offload_member_results.py). Find event 01180 in the first answer. For the second request compare the leader's preview with the entire inventory returned to the caller. Component 1133 belongs to team-8.
- [Pass a report ID from an engineer to a manager to find a critical incident](handing_a_result_to_a_member.py). Compare the report ID in the answer with the stored ID. The manager should find issue 00640 on api-2 with a ten-second timeout.
- [Compare how three team members store the same kind of metrics](member_store_settings.py). Expect five error samples per service. Compare the API analyst's default preview with the scheduler's two-line preview. The worker stores the full text, which can increase token usage.

Try increasing `preview_lines` in the first example. Watch the leader’s message length change while the caller receives the same inventory.

## What gets stored

| Where the answer appears | What you get |
| --- | --- |
| Leader’s delegation result | A preview and a result ID for a long answer |
| Member’s stored history | A preview by default. Set `ResultStore(member_responses=False)` to keep member responses in full. |
| `output.member_responses` returned by `team.run` | The original answer |

The leader and members can read stored results in the same session. A member inherits the team store by default. A custom `ResultStore` changes the threshold and preview while keeping the team's storage backend. Set `offload_tool_results=False` on a member to opt out.

Offloading saves context. The same answer can occupy space in both the leader's delegation result and the member's stored run. Failed tools, read-back results, media and tools that end a run stay inline. In the inventory example the last tool ends the builder's run. The leader receives that answer through a separate delegation tool, so the leader can still offload it.

Use `SqliteDb` or `PostgresDb`. See the [agent examples](../../02_agents/20_result_offloading/) for expiry, session deletion and PostgreSQL storage.
