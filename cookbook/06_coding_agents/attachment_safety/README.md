# Inspect staged attachments

Start with the [Claude setup](../claude-agent-sdk/README.md), then run one command from the repository root with that environment active. Each invocation sends two provider requests and can incur charges.

```bash
python cookbook/06_coding_agents/attachment_safety/attachment_staging.py
python cookbook/06_coding_agents/attachment_safety/attachment_staging.py --keep
```

The first turn reads a sample note and reports the owner, Priya Raman. A new agent instance uses the same session and a different workspace. It receives no new attachment. Check that its Read path points into `second/` and look for `tangerine-88` in the answer. An answer alone cannot establish that Claude reopened the file.

By default each turn removes the staged inputs after use. With `--keep`, look for `notes.txt` under both workspaces until the script exits. Both modes use temporary SQLite and remove the demo folder at exit. SDK state can persist separately.

## Where the files go

Agno stages file bytes under the current workspace's `.agno/uploads/<run_id>/`. The session retains the original input. A historical path can help explain a relocation. It does not authorize writing outside the active workspace.

When staging creates a run directory, normal cleanup removes that entire directory, including files added beside the inputs. A preexisting directory retains unrelated files. Store durable outputs elsewhere.

Failed staging rolls back newly created files. Agno rejects symlinked upload directories and unsafe run IDs before launching the SDK. Such input errors do not trigger agent retries. Keep each working directory private. These checks do not isolate concurrently running code.

## Verify failure behavior offline

The framework tests cover partial writes, refused paths, restoration failures, retry behavior and cleanup of files added by the harness. Run them in the development environment without model credentials.

```bash
.venv/bin/python -m pytest libs/agno/tests/unit/agents/test_media_staging_safety.py -q
```
