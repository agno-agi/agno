# Team hooks

Run from the repository root in an activated environment. Install the dependencies and set `OPENAI_API_KEY`. Model requests can incur charges. Use sample data.

```bash
uv pip install -e libs/agno openai
```

## Turn a question into a shared brief

```bash
python cookbook/03_teams/12_hooks/pre_hook_input.py
python cookbook/03_teams/12_hooks/pre_hook_input.py --simple
```

The [intake agent](pre_hook_input.py) checks whether a request needs both a designer and an engineer. On approval, both receive the rewritten brief. Compare the printed brief and plan with the short question about fonts. That question may stop at intake with `ERROR`. The intake call itself uses a model, and its decisions can vary.

## Check who contributed before sharing a plan

```bash
python cookbook/03_teams/12_hooks/post_hook_output.py
python cookbook/03_teams/12_hooks/post_hook_output.py --review
```

The [post-hook](post_hook_output.py) requires both specialists to finish with nonblank text and the leader to produce a plan of at least 100 characters. Look for both names beneath the plan. The `--review` option adds a model check and replaces an accepted plan with a summary and action list. Check the run status before displaying content. Model reviews can miss problems.

## Preview a notification after a stream

[Preview a Notification After Streaming](stream_hook.py) · The post-hook reads the recipient from run metadata and prints a local preview of the complete report. It runs after generation even when the response streams. No message is sent and the revenue figures are fictional. Change the fictional recipient in `metadata` and check the preview.

```bash
python cookbook/03_teams/12_hooks/stream_hook.py
```
