# Wiki and code search

Run an AgentOS that can turn a URL, image or PDF into a local Markdown page.
CodeSearch answers questions about the Agno checkout. Model calls can incur
charges and send selected files or snippets to the model provider. Use sample
material you are comfortable sharing. The local wiki and session database
live in this folder under the ignored data directory.

## Agents

| Agent | What it does |
|-------|--------------|
| **LocalWiki** | Reads and writes a markdown wiki. Ingest a URL, an attached image, or a PDF. It digests and files a page in one call. |
| **GitWiki** *(env-gated)* | The same agent with the wiki stored as a git repo. It auto-commits and pushes after each write. Registered when `WIKI_REPO_URL` and `WIKI_GITHUB_TOKEN` are set. |
| **NotionWiki** *(env-gated)* | The same agent with the wiki stored as a Notion database, one row per page. The database is the source of truth your team opens in Notion. Registered when `NOTION_API_KEY` and `NOTION_DATABASE_ID` are set. |
| **CodeSearch** | Answers questions about this repository, with file paths and line numbers. |

The three wiki agents can also produce downloadable HTML files. Agents run on **gpt-6.1-terra** by default, and you can use any model (see `_settings.py`).

## Get started

### 1. Create a virtual environment

```bash
uv venv .venvs/wiki --python 3.12
source .venvs/wiki/bin/activate
```

### 2. Install dependencies

```bash
uv pip install -r cookbook/01_examples/wiki/requirements.txt
```

### 3. Choose a backend

Set `OPENAI_API_KEY` in your shell. For the first run, leave `WIKI_REPO_URL` and
`NOTION_DATABASE_ID` unset. If backend credentials are already configured, GitWiki
can push commits and NotionWiki can edit the shared database. See [optional backends](#enable-the-other-wiki-backends).

LocalWiki can fetch web sources using Parallel MCP. A Parallel key is optional.
The default agent uses OpenAI. To try Gemini, change the model in
[_settings.py](_settings.py) and set `GOOGLE_API_KEY`.

### 4. Serve

```bash
python cookbook/01_examples/wiki/run.py
```

In a second terminal, check which agents are registered.

```bash
curl -fsS http://127.0.0.1:7777/config
```

Look for `local-wiki` and `code-search`. Ask LocalWiki to save a page called Workshop
with a reminder to book a room. Ask where it saved the page and check the
Markdown file under `cookbook/01_examples/wiki/data/wiki/`. Use Ctrl+C to stop the server.

To use the web interface, open [os.agno.com](https://os.agno.com) and sign in:

1. **Add OS** → **Local**
2. Connect to `http://127.0.0.1:7777`, call it Local AgentOS
3. Chat with your agents

## Enable the other wiki backends

LocalWiki and CodeSearch run with just `OPENAI_API_KEY`. GitWiki and NotionWiki are the same wiki agent pointed at a different backend, and each registers once its credentials are set.

### GitWiki: a wiki in a GitHub repo

The wiki lives in a git repo. Every write is auto-committed and pushed.

1. **Pick a repo** to hold the wiki. A fresh, empty repo is fine. Create it with an initial commit (tick *"Add a README"* on GitHub) so the `main` branch exists for the first clone.
2. **Create a token** with write access to that repo:
   - *Fine-grained PAT (recommended):* GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → **Generate new token**. Scope it to the one repo and set **Repository permissions → Contents → Read and write**.
   - *Classic PAT:* use the `repo` scope.
3. **Export and restart:**
   ```bash
   export WIKI_REPO_URL="https://github.com/<owner>/<repo>.git"  # HTTPS, not SSH
   export WIKI_GITHUB_TOKEN="github_pat_..."                     # contents: read and write
   export WIKI_BRANCH="main"                                     # optional, default: main
   ```

Set `WIKI_LOCAL_PATH` to override the clone directory. The URL must be HTTPS. SSH `git@…` URLs are rejected. The token is embedded for auth and scrubbed from logs. The clone is stored under `data/git-wiki/` (gitignored).

### NotionWiki: a wiki in a Notion database

The wiki is a Notion database, one row per page, that your team opens in Notion. The agent files markdown, and Notion stays the source of truth.

1. **Create an integration** at [notion.so/profile/integrations](https://www.notion.so/profile/integrations) → **New integration** → *Internal*. Copy its token (`ntn_…`). The default read, insert, and update content capabilities are all it needs.
2. **Create a database** for the wiki. Use a full-page database; table view is fine. The only column it needs is the built-in **title**, and the agent names each page. The wiki is flat: one row per page, no nested pages.
3. **Connect the integration to the database.** This step is easy to miss. Open the database as a full page → **•••** menu → **Connections** → add your integration. Without it, the API cannot see the database.
4. **Copy the database ID** from its URL. It's the 32-character hex in the path, before the `?v=` (the `v=` value is the view, so leave it out):
   ```
   https://www.notion.so/<workspace>/<DATABASE_ID>?v=<view_id>
   ```
5. **Export and restart:**
   ```bash
   export NOTION_API_KEY="ntn_..."
   export NOTION_DATABASE_ID="<32-char hex from the URL>"
   ```

Set `NOTION_WIKI_LOCAL_PATH` to override the mirror directory. By default the mirror lands under `data/notion-wiki/` (gitignored). On startup the backend rebuilds the mirror from Notion, so the database is always the source of truth.

## Try it

- **Ingest a URL** with LocalWiki: *"Add https://docs.agno.com/ to the wiki."* It fetches, digests, and files a page.
- **Ingest media** by attaching `evals/assets/sample-diagram.png` (or your own image or PDF) to LocalWiki: *"Digest this and file it under notes/."*
- **Ask the wiki:** *"What's in the wiki?"* or *"What does the wiki say about X?"*
- **Code Q&A** with CodeSearch: *"Which agents are registered in this demo?"*
- **Generate HTML** with LocalWiki: *"Render the wiki's docs page as a standalone HTML page."* It returns a downloadable `.html` file.

## Evals

Evals make additional model calls and can write to enabled wiki backends.
Use a test workspace. The commands below run from the repository root.

```bash
python -m cookbook.01_examples.wiki.evals               # run all cases (concise)
python -m cookbook.01_examples.wiki.evals -v            # stream the full agent run
python -m cookbook.01_examples.wiki.evals --case local_wiki_reports_state_honestly # run one case
```

Or from `cookbook/01_examples/wiki`:

```bash
python -m evals
python -m evals -v
python -m evals --case local_wiki_reports_state_honestly
```

Each case runs one agent once, then checks the response with `AgentAsJudgeEval` (an LLM rubric with a binary pass or fail) and optionally `ReliabilityEval` (a tool-call assertion). Results log to SQLite. Connect AgentOS at os.agno.com to see history.

## Extending

To add an agent: drop a file in `agents/`, register it in the `AgentOS(agents=[...])` list in `run.py`, add quick prompts to `config.yaml`, and restart. Add eval cases in `evals/_cases.py` once it's stable.

## Regenerating requirements

```bash
./cookbook/01_examples/wiki/generate_requirements.sh
```

Edits to `requirements.in` are the source of truth. The `.txt` is regenerated and pinned with `uv pip compile`.
