# Documentation examples

[Browse the documentation index](INDEX.md) to find the script behind an example.
Most scripts live in their topic folders. This folder holds runnable examples
written specifically for guides, including [session state](state/).

## Run the guides

From the repository root, run [the demo setup script](../../scripts/demo_setup.sh)
and set `OPENAI_API_KEY` for the OpenAI examples. Model calls can incur charges.
Other providers have their own setup instructions.

- [Context providers](context/) use a local refund policy and a read-only GitHub connection.
- [SDK](sdk/) shows how to extract package versions, review an API change and follow a task across runs.
- [Reasoning](reasoning/) covers native summaries, separate reasoning passes and research teams.
- [Models](models/) covers model strings, response caching, Gemini image streams, search and PostgreSQL, two ways to get structured output from Mercury and how to reuse a Claude response. See the folder for provider keys.
- [Tools](tools/) covers the calling agent, tool replacement, a stopping condition and approval before a news lookup or a Supabase schema review.
- [Multimodal](multimodal/) shows how to inspect an audio job, follow image events, review narration and choose video clips.
- [Human review](hitl/) covers confirmation, collecting missing fields and providing external results. Try the streaming reservation with a sample workshop. The script makes no real booking.
- [Agent UI](agent_ui/) connects a local browser app to web and finance agents with separate histories.
- [Workflows](workflows/) drafts a post from release notes and reuses it on the second run.
- [Storage reference](reference/) rehearses a database migration using only sample data in memory.
- [AgentOS](agent_os/) covers a local market analyst over A2A and AG-UI, a research demo and messaging interfaces. Follow the setup in that folder before starting a server. Use dedicated test accounts for chat examples because they can send messages.

### Guides for retired services

The index uses the page titles from the pinned documentation. Some related
examples teach a current way to perform the task.

- Atla Insights shut down. [Trace a run in SQLite](../24_observability/README.md#inspect-a-local-trace) to inspect the agent, model and tool spans locally.
- The DALL-E guides link to current image tools. The [music job example](multimodal/music_job_status.py) inspects a response without requesting or fetching audio.

### Sorting Hat

Follow [Install and Setup](https://docs.agno.com/sdk/setup) to try a single agent.
[Sorting Hat](sorting_hat.py) reads the [sample files](sample_files/) and prints a
proposed folder tree. It has no shell or file editing tools.

```bash
.venvs/demo/bin/python cookbook/99_docs/sorting_hat.py
```

### Workbench

[Workbench](workbench.py) takes the [setup guide](https://docs.agno.com/sdk/setup)
one step further by serving an agent with memory. Ask when the return train leaves,
then ask how much the train ticket and lunch cost together.

```bash
.venvs/demo/bin/python cookbook/99_docs/workbench.py
```

Both file examples give the agent read-only access to the samples. Keep the
workspace limited to files you are comfortable sharing with the model.

### Agno Assist

[Run AgentOS locally](https://docs.agno.com/agent-os/run-your-os) with
[Agno Assist](agno_assist.py). Ask how to give an agent session history and look
for links to the relevant docs. This example connects to `https://mcp.agno.com`.

```bash
.venvs/demo/bin/python cookbook/99_docs/agno_assist.py
```

Workbench and Agno Assist both serve on [localhost:7777](http://localhost:7777).
Start one at a time and stop it with Ctrl+C before switching. The servers store
local data in `tmp/workbench.db` and `tmp/agno.db`, respectively.

## Update the index

Keep a single copy of each example. When adding a docs page, set its `source`
to a path such as `cookbook/99_docs/agno_assist.py`. Use `curated_source` for
pages that adapt the script by hand. A *related* example links to a script
or illustrates the same task without declaring it as the source.

For a guide with inline code, look for the same lesson in a topic folder first.
Check code inside tabs and setup steps as well as standalone code blocks. If
an existing script covers the lesson, link it from the guide. Until the docs
pin includes that link, add the route and file to [related.json](related.json).
Use the docs route without a leading slash and list each script once. A guide
covering several tasks can link to more than one file. Remove the entry when
the pinned page declares the source or contains the same links.

With a local checkout of `agno-docs` next to this repository, run the check
from the Agno repository root. It reads a pinned Git commit and ignores local
docs edits.

```bash
.venv/bin/python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check
```

To review another docs commit, pass its full commit ID with `--docs-ref`.
To adopt it, update `DOCS_REF` in the [generator](../scripts/generate_docs_index.py),
run the command without `--check`, then review the index diff. An unexpected
missing script fails generation. Check the historical and standalone sections
for remaining gaps. The check verifies local paths and index freshness. It
doesn't execute the scripts or compare code blocks with their sources.

### Move a linked example

When you move a script referenced by the pinned documentation, add its old
and new repository paths to [moves.json](moves.json). Use `files` for a
renamed script or a lesson moving to another section. Use `folders` for a
directory move that preserves the relative paths inside it. End both folder
paths with `/`. Point each entry directly to the current location.

The generator uses the original file if it still exists. Otherwise it tries
an exact file mapping first, then the most specific matching folder. It
reports how many links used each mapping. Update [related.json](related.json)
directly for links maintained in this repository.

1. Regenerate the index without `--check`, review the changed links and run
   the check again. Run `.venv/bin/python -m pytest cookbook/scripts/tests/test_generate_docs_index.py`
   to verify the local links without a docs checkout.
2. Prepare the matching docs changes. Update source metadata, commands,
   code block titles and links to the current branch. Preserve URLs pinned
   to older commits where the original paths still exist.
3. Once the pinned docs revision uses the new paths, remove the corresponding
   mapping and rerun the check. The index should remain unchanged.
