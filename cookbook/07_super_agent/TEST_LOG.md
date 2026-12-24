# Super Agent test log

## 24 December 2026

Run the [commands in the README](README.md) from the repository root. The offline checks used isolated SQLite files and blocked external connections. All ten modules imported without keys, files or server startup. HTTP checks exercised app factories in process. The only simulated services were models, the documentation connection and Slack.

| Example | Status | Observed result |
| --- | --- | --- |
| [discovery.py](discovery.py) | PASS local | Ran twice without a key. Daily Brief appeared with its manifest description while the agent description stayed empty. |
| [diagnostics.py](diagnostics.py) | PASS local | Both runs returned the diagnostics report and identified the missing key. |
| [basic.py](basic.py) | PASS offline | Super Agent and the Goals list both returned HTTP 200. |
| [build_agents.py](build_agents.py) | PASS offline | Super Agent was discoverable and the registry supplied the model, calculator and functions. No live build. |
| [notes_and_memory.py](notes_and_memory.py) | PASS offline | Alice wrote a note through Super Agent and Bob read it through the registry toolkit. Verified the learning configuration only. |
| [source_and_docs.py](source_and_docs.py) | PASS offline | Super Agent could read basic.py with the docs service unavailable. |
| [managed_access.py](managed_access.py) | PASS offline | Verified anonymous and signed discovery, all seven HTTP permission cases and owner-only session access with a scripted model. |
| [background_runs.py](background_runs.py) | PASS offline | A scripted manager started a real shortened workflow, handled a second message and returned the IAM result on request. With reports enabled, the stored second turn contained the result and report metadata. |
| [compaction.py](compaction.py) | PASS offline | Two seven-turn conversations each folded once. The scripted summarizer received the original contact and the final request included the summary. Used a local tokenizer cache. |
| [proactive_slack.py](proactive_slack.py) | PASS offline | Two fresh starts each created a proposal. Two triggers per start produced one scripted model call and one simulated Slack post. |

Reproduce the permission checks with the development environment active.

```bash
python -m pytest libs/agno/tests/unit/os/test_run_authorization.py::test_regular_user_cookbook_permissions_and_session_history
```

Live model answers, the hosted docs service and Slack delivery remain unverified. [Earlier manager results](HISTORY.md) use the previous paths.
