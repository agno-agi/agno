# Write and query a wiki

Install `openai` and set `OPENAI_API_KEY` in the [demo environment](../README.md).
The parent and wiki agents make paid requests. Use content you can share.

## Start with local pages

```bash
.venvs/demo/bin/python cookbook/12_context/05_wikis/filesystem_wiki.py
.venvs/demo/bin/python cookbook/12_context/05_wikis/two_wikis.py
```

[Filesystem wiki](filesystem_wiki.py) writes a deployment runbook and
asks the reader for the rollback step. Check the answer against the
printed page. [Two wikis](two_wikis.py) combines a writable product wiki
with a read-only voice guide. Look for `query_company_voice` in the tool
list and a draft that follows the guide.

[Web ingestion](web_ingestion.py) also needs `agno[mcp]`. The writer uses
Exa MCP to fetch PEP 602 and save a summary. The reader sees the saved
page. The public service receives the query and can use `EXA_API_KEY`
if set.

```bash
.venvs/demo/bin/python cookbook/12_context/05_wikis/web_ingestion.py
```

These three examples remove their temporary directories on exit.

## Publish a demo wiki

Review [the Git writer](git_wiki.py) and [the Notion writer](notion_wiki.py)
before enabling writes. Run without `--publish` to see the setup instructions.

With `--publish` and credentials, writes affect the remote service. Only the temporary clone or mirror is removed on exit. Optionally set `WIKI_LOCAL_PATH` to an existing parent directory for temporary files.

- **Git** needs Git 2.31+, `WIKI_REPO_URL` and a `WIKI_GITHUB_TOKEN` with write access. Use a disposable HTTPS repository with an existing branch. The backend commits and pushes to `main` unless you set `WIKI_BRANCH`.
- **Notion** needs `notion-client`, `NOTION_API_KEY` and `NOTION_DATABASE_ID`. Share an empty test database with one data source with your integration. Give it read and write access. The example stops if it sees existing pages. Keep other writers out during the demo because a sync can replace blocks on every mirrored page.

```bash
.venvs/demo/bin/python cookbook/12_context/05_wikis/git_wiki.py --publish
.venvs/demo/bin/python cookbook/12_context/05_wikis/notion_wiki.py --publish
```
