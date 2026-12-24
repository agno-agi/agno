# Entity memory

Check whether a corrected fact supersedes the old one. In the second example, look for related entities before and after archiving a project.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [01_the_four_tools.py](01_the_four_tools.py)

Follow the Radar project from its first blocker to release.

```bash
.venvs/demo/bin/python cookbook/15_learning/04_entity_memory/01_the_four_tools.py
```

### [02_links_and_forget.py](02_links_and_forget.py)

Link people to projects and inspect an archived project in a fresh namespace.

```bash
.venvs/demo/bin/python cookbook/15_learning/04_entity_memory/02_links_and_forget.py
```

## The four tools

| Tool | Job |
|---|---|
| `remember_about` | Upsert an entity by name: facts, events, description, `note=` pointer |
| `link_entities` | Record a relationship; the edge lands on both entities |
| `search_entities` | Find entities; with no query, list by recency (browse) |
| `forget` | Retire a fact, or archive a whole entity (reversible) |
