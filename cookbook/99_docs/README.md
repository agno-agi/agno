# Documentation examples

Use the [documentation index](INDEX.md) to find the Python file behind a page on docs.agno.com. Most examples live in the chapter that teaches the feature. The folders here contain examples written for specific guides.

## Run a guide without a model

Try [the support role example](agent_os/access/support_role.py) from the repository root in an activated environment. It creates a sample user and role in an in-memory SQLite database. You need no credentials or running services.

```bash
uv pip install -e 'libs/agno[os,sqlite]'
python cookbook/99_docs/agent_os/access/support_role.py
```

The user can run the support agent. The same user has no access to the internal agent.

```text
support allowed
internal blocked
```

Change the agent ID in the role definition from `support` to `internal`. Run it again to see which request is allowed.

With the same setup you can try two more guides offline.

```bash
python cookbook/99_docs/tutorials/deep_research/review.py
python cookbook/99_docs/reference/migrations.py
```

The [supplier review](tutorials/deep_research/) combines two parallel checks. Look for a 30% margin and 84% on-time delivery. The [migration](reference/) moves two drafts into a session and back to separate rows. Both lists should show `first` before `second`.

## Choose a guide

Read the setup in the first column before running a script. Live examples can incur charges and send sample data to providers. Use test accounts for messaging integrations.

| Guide | First script | What to try |
| --- | --- | --- |
| [AgentOS](agent_os/) | [support_role.py](agent_os/access/support_role.py) | Check access locally, then [serve Agno Assist](../05_agent_os/00_quickstart/) and ask about a feature. |
| [Agent UI](agent_ui/) | [agentos.py](agent_ui/agentos.py) | Switch between a web agent and a finance agent with separate histories. |
| [Agents](agents/) | [per_run_schema.py](agents/per_run_schema.py) | Give the same agent two tasks with different response types. |
| [Context](context/) | [refund_policy.py](context/refund_policy.py) | Ask for a refund deadline and check the file citation. |
| [Human review](hitl/) | [confirmation_stream.py](hitl/confirmation_stream.py) | Pause a stream before confirming a sample reservation. |
| [Models](models/) | [model_string.py](models/model_string.py) | Choose a provider and model with one string. |
| [Multimodal](multimodal/) | [image_events.py](multimodal/image_events.py) | Follow the events from an image request. |
| [Reasoning](reasoning/) | [native_reasoning.py](reasoning/native_reasoning.py) | Compare two choices with native reasoning. |
| [API reference](reference/) | [migrations.py](reference/migrations.py) | Downgrade and upgrade a sample session database in memory. |
| [SDK](sdk/) | [notes.py](sdk/notes.py) | Find a release note in SQLite or [ask about three files](sdk/setup/). |
| [Session state](state/) | [state_in_instructions.py](state/state_in_instructions.py) | Put a session value into an agent’s instructions. |
| [Teams](teams/) | [debug_team.py](teams/debug_team.py) | Trace delegation and ask a follow-up. |
| [Tools](tools/) | [order_status.py](tools/order_status.py) | Answer a delivery question from an order record. |
| [Tutorials](tutorials/) | [review.py](tutorials/deep_research/review.py) | Run two independent checks on a fictional supplier and review the risk. |
| [Workflows](workflows/) | [blog_generator.py](workflows/blog_generator.py) | Write a post from release notes and reuse it on the second run. |

### Guides for retired services

The index keeps the page titles from the pinned documentation. Some pages link to a current way to perform the task.

- For Atla Insights, [trace a run in SQLite](../24_observability/README.md#inspect-a-local-trace) to inspect the agent, model and tool spans.
- The DALL-E guides link to current image tools. The [music job example](multimodal/music_job_status.py) inspects a response without requesting or fetching audio.

## Update the index

Keep a single copy of each example. When adding a docs page, set its `source`
to a path such as `cookbook/99_docs/sdk/setup/sorting_hat.py`. Use `curated_source` for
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
